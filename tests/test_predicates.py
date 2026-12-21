"""The predicate registry agrees with every setting that holds part of a predicate's meaning."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from test_update import corpus, loaders, quiet  # noqa: F401  (fixture)
from spoken_record.build import update
from spoken_record.ingestion import dump_json
from spoken_record.predicates import Predicate, PredicateRegistry, load_problems, problems
from spoken_record.relation_models import RelationExtractionConfig
from spoken_record.validate import validate_build
from spoken_record.verification_models import VerificationConfig
from spoken_record.views_models import ViewsConfig
from spoken_record.web_models import WebExportConfig

REPOSITORY = Path(__file__).resolve().parents[1]
CONFIG = REPOSITORY / "config"


def hop_settings():
    read = lambda name, model: model.model_validate_json((CONFIG / name).read_bytes())  # noqa: E731
    return (PredicateRegistry.model_validate_json((CONFIG / "predicates.hop-v1.json").read_bytes()),
            read("relations.glirel-proposals-v2.json", RelationExtractionConfig),
            read("verification.nli-large-v2.json", VerificationConfig),
            read("web.hop-v3.json", WebExportConfig), read("views.hop-v1.json", ViewsConfig))


def changed(model, **fields):
    return model.model_copy(update=fields)


def test_the_hop_registry_agrees_with_the_hop_settings():
    registry, relations, verification, web, views = hop_settings()
    assert problems(registry, relations, verification, web, views) == []
    corpus_steps = json.loads((CONFIG.parent / "config/hop.json").read_text())["steps"]
    assert corpus_steps["predicates"] == "config/predicates.hop-v2.json"
    assert corpus_steps["discourse"] == "config/discourse.en-v1.json"
    assert load_problems(lambda path: (REPOSITORY / path).read_bytes(), SimpleNamespace(**corpus_steps)) == []


def test_the_second_registry_adds_the_claim_predicates_and_examples():
    """Version 2 (Phase 4) keeps the 13 predicates of version 1 with the same meaning, and adds
    the two experimental ones the bounded claims give, examples for every predicate, and the
    rules the checks after the merge read."""
    first, *_ = hop_settings()
    second = PredicateRegistry.model_validate_json((CONFIG / "predicates.hop-v2.json").read_bytes())
    assert [p.id for p in second.predicates][:13] == [p.id for p in first.predicates]
    for old in first.predicates:
        new = second.get(old.id)
        assert new.model_dump(exclude={"examples", "temporal", "polarity_neutral"}) == old.model_dump(
            exclude={"examples", "temporal", "polarity_neutral"})
    claims = [p for p in second.predicates if p.source == "claims"]
    assert [p.id for p in claims] == ["causes", "necessary_for"]
    assert all(p.experimental and p.extraction is None and p.subject_types == p.object_types == ["Concept"] for p in claims)
    assert all(len(p.examples.positive) >= 2 and len(p.examples.negative) >= 2 for p in second.predicates)
    assert {p.id for p in second.predicates if p.temporal.object_not_after} == {"criticized", "rejected"}
    assert {p.id for p in second.predicates if p.polarity_neutral} == {"view_on", "work_about"}


def test_a_claim_predicate_has_no_extraction_settings_and_a_proposed_one_has():
    registry, *_ = hop_settings()
    with pytest.raises(ValidationError, match="claim predicate"):
        Predicate.model_validate({**registry.get("view_on").model_dump(), "source": "claims"})
    second = PredicateRegistry.model_validate_json((CONFIG / "predicates.hop-v2.json").read_bytes())
    with pytest.raises(ValidationError, match="claim predicate"):
        Predicate.model_validate({**second.get("causes").model_dump(), "source": "relations"})


def test_every_predicate_has_a_definition_category_and_wording():
    registry, *_ = hop_settings()
    assert len(registry.predicates) == 13
    assert all(p.definition and p.wording and p.inverse_wording for p in registry.predicates)
    assert {p.category for p in registry.predicates} == {"claim", "historical", "bibliographical", "agreement", "disagreement"}
    assert [p.id for p in registry.predicates if p.symmetric] == ["agreed_with"]
    assert registry.get("authored").external.model_dump() == {"wikidata_property": "P50", "direction": "inverse"}


@pytest.mark.parametrize("change, expected", [
    ("prompt", "student_of prompt (relations)"),
    ("template", "student_of hypothesis (verify)"),
    ("label", "student_of wording (web)"),
    ("group", "student_of group (web)"),
    ("hidden", "student_of hidden (web)"),
    ("genealogy", "building on (genealogy)"),
    ("table", "critical (table)"),
    ("unknown web label", "web predicate_labels names 'taught'"),
    ("missing predicate", "predicates proposed (relations)"),
])
def test_each_disagreement_is_named(change, expected):
    registry, relations, verification, web, views = hop_settings()
    if change == "prompt":
        labels = [changed(l, prompt_label="pupil of") if l.canonical_predicate == "student_of" else l for l in relations.labels]
        relations = changed(relations, labels=labels)
    elif change == "template":
        verification = changed(verification, templates={**verification.templates, "student_of": "{subject} learned from {object}."})
    elif change == "label":
        web = changed(web, predicate_labels={**web.predicate_labels, "student_of": "pupil of"})
    elif change == "group":
        web = changed(web, predicate_groups={**web.predicate_groups, "student_of": "Texts"})
    elif change == "hidden":
        web = changed(web, hidden_predicates=[*web.hidden_predicates, "student_of"])
    elif change == "genealogy":
        views = changed(views, genealogy=changed(views.genealogy, builds_on=["influenced_by"]))
    elif change == "table":
        views = changed(views, table=changed(views.table, critical=["rejected", "criticized"]))
    elif change == "unknown web label":
        web = changed(web, predicate_labels={**web.predicate_labels, "taught": "taught"})
    elif change == "missing predicate":
        relations = changed(relations, labels=[l for l in relations.labels if l.canonical_predicate != "founded"])
    found = problems(registry, relations, verification, web, views)
    assert found and any(problem.startswith(expected) for problem in found), found


def entry(**fields):
    base = {"id": "taught", "definition": "d", "wording": "taught", "inverse_wording": "taught by",
            "subject_types": ["Person"], "object_types": ["Person"], "directed": True, "symmetric": False,
            "category": "historical", "extraction": {"prompt_label": "taught"},
            "verification": {"template": "{subject} taught {object}.", "reverse_check": True}}
    return Predicate.model_validate({**base, **fields})


@pytest.mark.parametrize("fields", [
    {"symmetric": True},
    {"verification": {"template": "{subject} taught {object}.", "reverse_check": False}},
    {"verification": {"template": "{subject} taught someone.", "reverse_check": True}},
    {"external": {"wikidata_property": "P802"}},
    {"external": {"wikidata_property": "802", "direction": "same"}},
    {"object_types": ["Work"], "temporal": {"overlap": True}},
    {"category": "rumour"},
])
def test_a_registry_entry_that_contradicts_itself_is_refused(fields):
    entry()
    with pytest.raises(ValidationError):
        entry(**fields)


def test_ids_are_unique():
    with pytest.raises(ValidationError):
        PredicateRegistry(version="x", predicates=[entry(), entry()])


def registry_for(root, steps) -> dict:
    """A registry that says what the settings of the test workspace say."""
    relations = RelationExtractionConfig.model_validate_json((root / steps["relations"]).read_bytes())
    verification = VerificationConfig.model_validate_json((root / steps["verify"]).read_bytes())
    web = WebExportConfig.model_validate_json((root / steps["web"]).read_bytes())
    builds_on = set(web.identity_review.builds_on)
    rows = []
    for label in relations.labels:
        pid = label.canonical_predicate
        wording = web.predicate_labels.get(pid, pid.replace("_", " "))
        rows.append({"id": pid, "definition": f"{pid} as the settings use it", "wording": wording,
                     "inverse_wording": web.inverse_labels.get(pid, f"{wording} (by)"),
                     "subject_types": label.allowed_head, "object_types": label.allowed_tail,
                     "directed": label.asymmetric, "symmetric": not label.asymmetric, "category": "historical",
                     **({"lineage": "builds_on"} if pid in builds_on else {}),
                     "extraction": {"prompt_label": label.prompt_label, "wordings": label.wordings},
                     "verification": {"template": verification.templates[pid], "reverse_check": label.asymmetric}})
    return {"schema_version": 1, "version": "test/1", "predicates": rows}


def test_a_build_with_a_disagreeing_registry_does_not_start_and_an_agreeing_one_is_validated(corpus):  # noqa: F811
    root, steps = corpus
    registry = registry_for(root, steps)
    registry["predicates"][0]["wording"] = "something else"
    dump_json(root / "predicates.json", registry)
    config = json.loads((root / "corpus.json").read_text())
    config["steps"]["predicates"] = "predicates.json"
    dump_json(root / "corpus.json", config)
    with pytest.raises(ValueError, match="predicate registry and the settings disagree"):
        update(root, "corpus.json", "HoP 1", "refused", loaders=loaders(), progress=quiet)
    assert not (root / "data/builds/refused").exists()

    dump_json(root / "predicates.json", registry_for(root, steps))
    build = update(root, "corpus.json", "HoP 1", "agreed", loaders=loaders(), progress=quiet)
    assert (build / "settings/predicates.json").is_file()
    report = validate_build(root, build)
    assert "predicate registry agrees with the relation, verification, web and views settings" in report["checks"]
