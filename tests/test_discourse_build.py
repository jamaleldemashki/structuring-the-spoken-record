"""A build with the discourse step: readings and claims in the episode folders, the checks after
the merge in the build, a withheld relation kept in graph.json but not drawn, and validation that
redoes the checks. The transcripts are invented, the models are the offline fakes of test_update."""

import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("en_core_web_sm")

from test_ingestion import PROFILE  # noqa: E402
from test_predicates import registry_for  # noqa: E402
from test_update import loaders, quiet, write_episode, write_steps  # noqa: E402
from spoken_record.build import update  # noqa: E402
from spoken_record.ingestion import dump_json, read_jsonl  # noqa: E402
from spoken_record.validate import validate_build  # noqa: E402

REPOSITORY = Path(__file__).resolve().parents[1]
TEXTS = {
    # Every sentence that names both is a supposition: nothing here says Pāṇini held a view on free will.
    "HoP001.json": ["Imagine that Pāṇini defends free will. ", "The grammar has many rules. "] * 6,
    "HoP002.json": ["Later Pāṇini returns to free will. ", "Pāṇini says that every rule requires free will. "] * 6,
}


@pytest.fixture
def corpus(tmp_path):
    root = tmp_path
    (root / "HoP/01_whisper").mkdir(parents=True)
    audit = [write_episode(root, name, number, parts) for number, (name, parts) in enumerate(TEXTS.items(), 1)]
    (root / "audit.jsonl").write_text("".join(json.dumps(row) + "\n" for row in audit))
    (root / "meta.jsonl").write_text("".join(json.dumps({"filename": name, "title": f"{n}. Synthetic",
                                                          "series": "Medieval"}) + "\n" for n, name in enumerate(TEXTS, 1)))
    (root / "quarantine.jsonl").write_text("")
    dump_json(root / "profile.json", PROFILE)
    steps = write_steps(root)
    claimed = json.loads((REPOSITORY / "config/predicates.hop-v2.json").read_bytes())["predicates"][-2:]
    dump_json(root / "web.json", {"schema_version": 2,
                                  "predicate_labels": {p["id"]: p["wording"] for p in claimed},
                                  "inverse_labels": {p["id"]: p["inverse_wording"] for p in claimed}})
    registry = registry_for(root, steps)
    registry["predicates"] += claimed
    dump_json(root / "predicates.json", registry)
    shutil.copy(REPOSITORY / "config/discourse.en-v1.json", root / "discourse.json")
    steps = {**steps, "predicates": "predicates.json", "discourse": "discourse.json"}
    dump_json(root / "corpus.json", {"schema_version": 1, "corpus_id": "hop", "profile": "profile.json",
              "metadata": "meta.jsonl", "audit": "audit.jsonl", "quarantine": "quarantine.jsonl",
              "episode_codes": {"series_field": "sub_show", "number_fields": ["title"]}, "steps": steps,
              "merge_by_wikidata": ["Person", "Place"]})
    return root


def the_relation(graph, number=1):
    """The view on free will found in one episode (the test corpus does not join ideas across episodes)."""
    (episode,) = [e["id"] for e in graph["episodes"] if e["title"].startswith(f"{number}.")]
    (relation,) = [r for r in graph["relations"] if r["predicate"] == "view_on"
                   and {e["episode_id"] for e in r["evidence"]} == {episode}]
    return relation


def test_a_relation_only_supposed_is_withheld_and_kept_with_its_reasons(corpus):
    build = update(corpus, "corpus.json", "HoP 1", "supposed", loaders=loaders(), progress=quiet)
    folder = corpus / "data/episodes/hop/HoP001"
    assert json.loads((folder / "manifest.json").read_bytes())["parts"]["discourse"]["files"]
    readings = read_jsonl(folder / "relation_readings.jsonl")
    assert readings and {r["function"] for r in readings} == {"hypothetical_example"}

    graph = json.loads((build / "graph.json").read_bytes())
    relation = the_relation(graph)
    assert (relation["decision"], relation["status"], relation["checks"]) == ("supported", "withheld", ["discourse"])
    piece = relation["evidence"][0]
    assert piece["function"] == "hypothetical_example" and piece["assertive"] is False
    assert piece["reasons"] == ["hypothetical_example"]
    text = next(p["text"] for p in graph["passages"] if p["id"] == piece["passage_id"])
    passage = next(p for p in graph["passages"] if p["id"] == piece["passage_id"])
    start, end = piece["focal"]
    assert text[start - passage["char_start"]:end - passage["char_start"]].startswith("Imagine that")
    assert relation["occurrences"] <= len(relation["evidence"])
    edges = json.loads((corpus / "export/supposed-web/data/edges.json").read_bytes())
    assert not [e for e in edges if e["kind"] == "relation"]
    assert graph["counts"]["withheld_relations"] == 1

    report = validate_build(corpus, build)
    assert any(line.startswith("1 checks after the merge redone (1 withheld)") for line in report["checks"])
    assert "graph.json rebuilt from the records and the episode folders, byte for byte" in report["checks"]


def test_one_sentence_that_states_it_is_enough_and_its_quote_is_exact(corpus):
    build = update(corpus, "corpus.json", "HoP 1-2", "stated", loaders=loaders(), progress=quiet)
    graph = json.loads((build / "graph.json").read_bytes())
    assert the_relation(graph)["status"] == "withheld"
    relation = the_relation(graph, 2)
    assert relation["status"] == "asserted"
    assert {e["function"] for e in relation["evidence"] if e["nli"] == "supported"} == {
        "historical_assertion", "philosophical_attribution"}
    # Pieces of one sentence share an occurrence; a relation counts each sentence once.
    assert relation["occurrences"] == len({e["occurrence"] for e in relation["evidence"]})
    (edge,) = [e for e in json.loads((corpus / "export/stated-web/data/edges.json").read_bytes()) if e["kind"] == "relation"]
    assert edge["source"] == relation["source"] and edge["target"] == relation["target"]
    passages = {p["id"]: p for p in json.loads((corpus / "export/stated-web/data/passages.json").read_bytes())}
    for quote in edge["quotes"]:
        text = passages[quote["passage_id"]]["text"]
        assert not text[slice(*quote["sentence"])].startswith("Imagine")
        assert {text[slice(*span)] for span in quote["ends"]} <= {"Pāṇini", "free will"}
    claims = json.loads((corpus / "export/stated-web/data/claims.json").read_bytes())
    assert claims and {(c["family"], c["form"]) for c in claims} == {("necessary_condition", "requires")}
    assert validate_build(corpus, build)["skipped"] == []


def test_a_build_without_the_discourse_step_is_as_before(corpus):
    config = json.loads((corpus / "corpus.json").read_bytes())
    del config["steps"]["discourse"]
    dump_json(corpus / "corpus.json", config)
    build = update(corpus, "corpus.json", "HoP 1", "plain", loaders=loaders(), progress=quiet)
    graph = json.loads((build / "graph.json").read_bytes())
    assert "claims" not in graph and "status" not in the_relation(graph)
    assert not (build / "assertion_checks.jsonl").exists()
    assert not (corpus / "export/plain-web/data/claims.json").exists()


def test_the_semantic_export_keeps_the_checks_and_the_claims_and_conforms(corpus):
    """The withheld relation, the reading of each piece and the claim reach the RDF; the shapes
    hold in both engines and the competency questions give what graph.json gives."""
    rdflib = pytest.importorskip("rdflib")
    pytest.importorskip("pyoxigraph")
    pytest.importorskip("pyshacl")
    pytest.importorskip("yaml")
    from test_semantic import BASE, SR, oxigraph_focus, read_graph
    from spoken_record.semantic import export_build
    from spoken_record.semantic.check import check_export
    from spoken_record.semantic.shapes import pyshacl_focus_by_shape

    build = update(corpus, "corpus.json", "HoP 1-2", "stated", loaders=loaders(), progress=quiet)
    dump_json(corpus / "semantic.json", {"schema_version": 1, "base_iri": BASE, "okf": {"description": "A test bundle."}})
    out = export_build(corpus, build, corpus / "semantic.json", corpus / "export/semantic", progress=quiet)
    g = read_graph(out)
    assert set(g.subjects(SR.validationStatus, SR.withheld)) and set(g.subjects(SR.validationStatus, SR.asserted))
    assert set(g.subjects(SR.discourseFunction, SR.hypotheticalExample))
    claims = sorted(g.subjects(SR.claimFamily, SR.necessaryCondition))
    assert len(claims) == 6  # the sentence comes six times
    claim = claims[0]
    assert (claim, SR.stance, SR.holds) in g and (claim, SR.assertive, rdflib.Literal(True)) in g
    proposition = g.value(claim, SR.proposition)
    assert str(g.value(proposition, SR.text)) == "every rule requires free will"
    conforms, by_shape = pyshacl_focus_by_shape(g)
    assert conforms, by_shape
    assert oxigraph_focus(g) == {}
    check = check_export(out, progress=quiet)
    assert check["validation"]["conforms"]
    assert all(q["same"] for q in check["questions"]), [q for q in check["questions"] if not q["same"]]
    rows = {q["question"][:4]: q["rows"] for q in check["questions"]}
    assert rows["cq11"] == 6 and rows["cq12"] == 0
    page = next((out / "okf").rglob("*.md"), None)
    assert page is not None
    texts = "\n".join(p.read_text() for p in (out / "okf").rglob("*.md"))
    assert "## Found but withheld" in texts and "## Claims attributed here" in texts
