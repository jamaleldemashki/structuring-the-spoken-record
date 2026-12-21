"""Tests for the semantic export (spoken_record.semantic): RDF layers, SHACL shapes, competency
questions and the Open Knowledge Format bundle.

A small build of two synthetic episodes (the fakes of test_update) is exported once; every test
reads that export, or a changed copy of its graph.
"""

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("rdflib")
pytest.importorskip("pyoxigraph")
pytest.importorskip("pyshacl")
pytest.importorskip("yaml")

import pyoxigraph  # noqa: E402
import rdflib  # noqa: E402
import yaml  # noqa: E402
from rdflib import RDF, Literal, URIRef  # noqa: E402

from test_predicates import registry_for  # noqa: E402
from test_update import PROFILE, TEXTS, dump_json, loaders, quiet, write_episode, write_steps  # noqa: E402
from spoken_record.build import update  # noqa: E402
from spoken_record.semantic import export_build  # noqa: E402
from spoken_record.semantic.check import check_export, load_store  # noqa: E402
from spoken_record.semantic.okf import check_bundle, lifespan, markdown_text, relative, slug  # noqa: E402
from spoken_record.semantic.shapes import (  # noqa: E402
    close_types, focus_by_shape, oxigraph_results, pyshacl_focus_by_shape)

SR = rdflib.Namespace("https://spoken-record.example/ontology#")
PROV = rdflib.Namespace("http://www.w3.org/ns/prov#")
OA = rdflib.Namespace("http://www.w3.org/ns/oa#")
BASE = "https://spoken-record.example/test/"


def make_build(root: Path) -> Path:
    (root / "HoP/01_whisper").mkdir(parents=True)
    audit = [write_episode(root, name, number, parts) for number, (name, parts) in enumerate(TEXTS.items(), 1)]
    (root / "audit.jsonl").write_text("".join(json.dumps(row) + "\n" for row in audit))
    (root / "meta.jsonl").write_text("".join(json.dumps({"filename": name, "title": f"{n}. Synthetic",
                                                         "series": "Medieval"}) + "\n" for n, name in enumerate(TEXTS, 1)))
    (root / "quarantine.jsonl").write_text("")
    dump_json(root / "profile.json", PROFILE)
    steps = write_steps(root)
    dump_json(root / "predicates.json", registry_for(root, steps))
    steps["predicates"] = "predicates.json"
    dump_json(root / "corpus.json", {"schema_version": 1, "corpus_id": "hop", "profile": "profile.json",
              "metadata": "meta.jsonl", "audit": "audit.jsonl", "quarantine": "quarantine.jsonl",
              "episode_codes": {"series_field": "sub_show", "number_fields": ["title"]}, "steps": steps,
              "merge_by_wikidata": ["Person", "Place"]})
    dump_json(root / "semantic.json", {"schema_version": 1, "base_iri": BASE, "okf": {"description": "A test bundle."}})
    return update(root, "corpus.json", "HoP 1-2", "small", loaders=loaders(), progress=quiet)


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    root = tmp_path_factory.mktemp("semantic")
    build = make_build(root)
    out = export_build(root, build, root / "semantic.json", root / "export/one", progress=quiet)
    return root, build, out


def read_graph(out: Path) -> rdflib.Graph:
    g = rdflib.Graph()
    for name in ("ontology.ttl", "vocabulary.ttl"):
        g.parse(out / name, format="turtle")
    for path in sorted(out.glob("*.nt.gz")):
        g.parse(data=gzip.open(path).read().decode("utf-8"), format="nt")
    return g


def oxigraph_focus(g: rdflib.Graph) -> dict[str, set[str]]:
    store = pyoxigraph.Store()
    store.load(input=g.serialize(format="nt", encoding="utf-8"), format=pyoxigraph.RdfFormat.N_TRIPLES)
    close_types(store)
    return focus_by_shape(oxigraph_results(store))


# -- RDF ---------------------------------------------------------------------------------------

def test_every_layer_reads_the_same_in_two_parsers(exported):
    _, _, out = exported
    report = json.loads((out / "report.json").read_text())
    total = 0
    for layer, row in report["layers"].items():
        data = gzip.open(out / row["file"]).read()
        g = rdflib.Graph()
        g.parse(data=data.decode("utf-8"), format="nt")
        store = pyoxigraph.Store()
        store.load(input=data, format=pyoxigraph.RdfFormat.N_TRIPLES)
        assert len(g) == len(store) == row["triples"], layer
        total += row["triples"]
    assert total == report["triples"]
    for name in ("ontology.ttl", "vocabulary.ttl", "shapes.ttl"):
        g = rdflib.Graph()
        g.parse(out / name, format="turtle")
        store = pyoxigraph.Store()
        store.load(path=str(out / name), format=pyoxigraph.RdfFormat.TURTLE)
        assert len(g) == len(store) > 0, name


def test_the_export_is_the_same_byte_for_byte_when_run_again(exported):
    root, build, out = exported
    again = export_build(root, build, root / "semantic.json", root / "export/two", progress=quiet)
    first = {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file() and p.name != "report.json"}
    second = {p.relative_to(again).as_posix(): p.read_bytes() for p in again.rglob("*") if p.is_file() and p.name != "report.json"}
    assert first == second


def test_an_existing_export_folder_is_not_overwritten(exported):
    root, build, out = exported
    with pytest.raises(FileExistsError):
        export_build(root, build, root / "semantic.json", out, progress=quiet)


def test_statements_are_resources_and_nothing_is_declared_the_same_as_wikidata(exported):
    _, _, out = exported
    g = read_graph(out)
    predicates = set(g.subjects(RDF.type, SR.Predicate))
    assert predicates
    used = set(g.predicates())
    assert not predicates & used, "a predicate of the registry is used as an RDF property"
    assert not list(g.triples((None, rdflib.OWL.sameAs, None)))
    exact = list(g.triples((None, rdflib.SKOS.exactMatch, None)))
    assert all((s, SR.resolutionStatus, SR.reviewed) in g for s, _, _ in exact)
    assertions = set(g.subjects(RDF.type, SR.RelationAssertion))
    associations = set(g.subjects(RDF.type, SR.CoOccurrence)) | set(g.subjects(RDF.type, SR.ContextualAssociation))
    assert assertions and associations and not assertions & associations
    assert all((a, PROV.wasGeneratedBy, None) in g for a in assertions)


# -- SHACL -------------------------------------------------------------------------------------

def test_the_export_conforms_and_both_engines_agree(exported):
    _, _, out = exported
    g = read_graph(out)
    conforms, found = pyshacl_focus_by_shape(g)
    assert conforms and found == {}
    assert oxigraph_focus(g) == {}


def first(g, query):
    rows = list(g.query("PREFIX sr: <https://spoken-record.example/ontology#> " + query))
    assert rows, query
    return rows[0][0]


def no_identifier(g):
    p = first(g, "SELECT ?p WHERE { ?p a sr:Passage }")
    g.remove((p, SR.identifier, None))
    return "Identified"


def wrong_endpoint_type(g):
    a = first(g, "SELECT ?a WHERE { ?a a sr:RelationAssertion }")
    concept = first(g, "SELECT ?e WHERE { ?e a <%svocabulary/Concept> }" % BASE)
    g.set((a, SR.subject, concept))
    return "EndpointTypes"


def broken_evidence(g):
    a = first(g, "SELECT ?a WHERE { ?a a sr:RelationAssertion }")
    g.add((a, SR.evidence, URIRef(BASE + "evidence/nowhere")))
    return "Assertion"


def stance_the_predicate_does_not_state(g):
    a = first(g, "SELECT ?a WHERE { ?a a sr:RelationAssertion }")
    g.add((a, SR.stance, SR.critical))
    return "PredicateCombination"


def no_attribution(g):
    a = first(g, "SELECT ?a WHERE { ?a a sr:RelationAssertion }")
    g.remove((a, SR.statedIn, None))
    return "Attribution"


def span_after_the_transcript(g):
    p = first(g, "SELECT ?p WHERE { ?p a sr:Passage }")
    g.set((p, OA.end, Literal(10 ** 9)))
    return "SpanInTranscript"


def span_backwards(g):
    m = first(g, "SELECT ?m WHERE { ?m a sr:Mention }")
    start = g.value(m, OA.start)
    g.set((m, OA.end, Literal(int(start))))
    return "Span"


def confidence_out_of_range(g):
    m = first(g, "SELECT ?m WHERE { ?m a sr:Mention ; sr:confidence ?c }")
    g.set((m, SR.confidence, Literal(1.5)))
    return "Scores"


def no_provenance(g):
    e = first(g, "SELECT ?e WHERE { ?e a sr:Entity }")
    g.remove((e, PROV.wasGeneratedBy, None))
    return "Provenance"


def another_archive(g):
    m = first(g, "SELECT ?m WHERE { ?m a sr:Mention }")
    entity = g.value(m, SR.denotes)
    foreign = URIRef("https://other.example/archive/entity/" + str(entity).rsplit("/", 1)[-1])
    for p, o in list(g.predicate_objects(entity)):
        g.add((foreign, p, o))
    g.set((m, SR.denotes, foreign))
    return "OneArchiveMention"


def supported_without_evidence(g):
    a = first(g, "SELECT ?a WHERE { ?a a sr:RelationAssertion ; sr:verification ?v . ?v sr:verdict sr:supported }")
    for e in g.objects(a, SR.evidence):
        g.set((g.value(e, SR.verification), SR.verdict, SR.abstain))
    return "PredicateCombination"


@pytest.mark.parametrize("change", [no_identifier, wrong_endpoint_type, broken_evidence, stance_the_predicate_does_not_state,
                                    no_attribution, span_after_the_transcript, span_backwards, confidence_out_of_range,
                                    no_provenance, another_archive, supported_without_evidence])
def test_each_kind_of_structural_error_is_found_by_both_engines(exported, change):
    _, _, out = exported
    g = read_graph(out)
    shape = change(g)
    conforms, found = pyshacl_focus_by_shape(g)
    assert not conforms and shape in found
    assert oxigraph_focus(g) == found


# -- competency questions ----------------------------------------------------------------------

def test_the_competency_questions_give_what_graph_json_gives(exported, tmp_path):
    _, _, out = exported
    copy = tmp_path / "copy"
    copy.mkdir()
    for p in out.iterdir():
        if p.is_file():
            (copy / p.name).write_bytes(p.read_bytes())
    check = check_export(copy, progress=quiet)
    assert check["validation"]["conforms"]
    assert len(check["questions"]) == 12
    assert all(q["same"] for q in check["questions"]), [q for q in check["questions"] if not q["same"]]
    assert any(q["rows"] for q in check["questions"])
    assert "check" in json.loads((copy / "report.json").read_text())


def test_counts_from_sparql_are_compared_as_numbers(tmp_path):
    from spoken_record.semantic.queries import answer

    store = pyoxigraph.Store()
    store.load(input=b"<http://x/a> <http://x/in> <http://x/e1> , <http://x/e2> .", format=pyoxigraph.RdfFormat.TURTLE)
    query = tmp_path / "q.rq"
    query.write_text("SELECT ?a (COUNT(?e) AS ?n) WHERE { ?a <http://x/in> ?e } GROUP BY ?a")
    found, _ = answer(store, query, BASE)
    assert found == {("a", 2)}


def test_the_store_can_be_kept_in_memory(exported):
    _, _, out = exported
    store = load_store(out)
    assert len(store) == json.loads((out / "report.json").read_text())["triples"] + sum(
        len(rdflib.Graph().parse(out / n, format="turtle")) for n in ("ontology.ttl", "vocabulary.ttl"))


# -- Open Knowledge Format ---------------------------------------------------------------------

def test_the_bundle_conforms_and_every_concept_keeps_its_id(exported):
    _, _, out = exported
    bundle = out / "okf"
    result = check_bundle(bundle)
    assert result["conformant"] and result["broken_links"] == 0 and result["internal_links"] > 0
    root = yaml.safe_load((bundle / "index.md").read_text().split("\n---\n", 1)[0][4:])
    assert root["okf_version"] == "0.3"
    ids = []
    for path in bundle.rglob("*.md"):
        if path.name in ("index.md", "log.md"):
            continue
        meta = yaml.safe_load(path.read_text().split("\n---\n", 1)[0][4:])
        assert meta["type"]
        if meta["type"] not in ("Guide",):
            ids.append(meta["x-spoken-record-id"])
    assert len(ids) == len(set(ids))
    graph = json.loads((exported[1] / "graph.json").read_text())
    assert {n["id"] for n in graph["nodes"]} <= set(ids)


def test_two_entities_with_one_name_keep_two_files_and_say_which_is_which(exported):
    _, _, out = exported
    pages = sorted((out / "okf/entities/concepts").glob("free-will--*.md"))
    assert len(pages) == 2
    for page in pages:
        text = page.read_text()
        assert "Other entities with this name:" in text
    listing = (out / "okf/entities/concepts/index.md").read_text()
    assert listing.count("free will (Concept, first in") == 2


def test_relations_keep_direction_evidence_and_their_footnotes(exported):
    _, _, out = exported
    page = next((out / "okf/entities/people").glob("panini--*.md")).read_text()
    meta = yaml.safe_load(page.split("\n---\n", 1)[0][4:])
    relations = meta["x-spoken-record-relations"]
    assert relations and all(r["direction"] in ("outgoing", "incoming") and r["evidence"] for r in relations)
    ids = {s["id"] for s in meta["sources"]}
    assert ids and all(f"[^{i}]" in page for i in ids)
    assert "## Discussed together" in page and "This says nothing about how they are related." in page
    episode = next((out / "okf/episodes").glob("hop001*.md")).read_text()
    assert "Related passages: [" in episode


def test_names_links_and_text_are_written_safely():
    assert slug("Pāṇini", "x") == "panini"
    assert slug("Ibn Rushd (Averroes)", "x") == "ibn-rushd-averroes"
    assert slug("…", "entity") == "entity"
    assert relative("entities/people/a.md", "episodes/hop-1.md") == "../../episodes/hop-1.md"
    assert relative("entities/people/a.md", "entities/people/b c.md") == "b%20c.md"
    assert markdown_text("[x](y) *a* # b") == "\\[x\\](y) \\*a\\* \\# b"
    assert markdown_text("1. first") == "1\\. first"
    assert lifespan({"start": -427, "end": -347, "basis": "birth_death"}) == "Lived 427 BCE to 347 BCE"
    assert lifespan({"start": 1926, "living": True, "basis": "birth_death"}) == "Born 1926, living"
    assert lifespan({"start": 1100, "end": 1150, "approximate": True, "basis": "floruit"}) == "Active about 1100 to 1150"
    assert lifespan({}) is None


# -- the command -------------------------------------------------------------------------------

def test_the_command_line_does_not_load_rdf_libraries_until_asked():
    code = ("import sys, spoken_record.cli; "
            "print(sorted(m for m in ('rdflib', 'pyoxigraph', 'pyshacl', 'yaml') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
