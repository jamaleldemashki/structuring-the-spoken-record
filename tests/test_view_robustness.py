"""The views on archives that cannot support all of them: empty, tiny, one episode, undated, without
concepts or links. Every view gives a result or says why not, the app data stays strict JSON, and
the capability manifest tells the app which views to offer."""

import copy
import json
import math

import pytest

from test_views import archive_data, encode, settings
from spoken_record.capabilities import capabilities
from spoken_record.views import FILES, view_files
from spoken_record.web_export import encode as encode_json

pytest.importorskip("sklearn")
pytest.importorskip("networkx")


def subset(data, passages):
    out = copy.deepcopy(data)
    out["passages.json"] = [p for p in out["passages.json"] if p["id"] in passages]
    for e in out["entities.json"]:
        e["occurrences"] = [o for o in e["occurrences"] if o["passage_id"] in passages]
        e["mention_count"] = len(e["occurrences"])
    out["entities.json"] = [e for e in out["entities.json"] if e["occurrences"]]
    ids = {e["id"] for e in out["entities.json"]}
    out["edges.json"] = [g for g in out["edges.json"] if g["source"] in ids and g["target"] in ids]
    episodes = {p["episode_id"] for p in out["passages.json"]}
    out["episodes.json"] = [e for e in out["episodes.json"] if e["id"] in episodes]
    return out


def without(data, **changes):
    out = copy.deepcopy(data)
    for name, keep in changes.items():
        out[name] = [row for row in out[name] if keep(row)]
    return out


BASE = archive_data()
ARCHIVES = {
    "empty": {"entities.json": [], "passages.json": [], "episodes.json": [], "edges.json": []},
    "one passage": subset(BASE, {"p00"}),
    "single episode": subset(BASE, {p["id"] for p in BASE["passages.json"] if p["episode_id"] == "e0"}),
    "no lifetimes": {**BASE, "entities.json": [{k: v for k, v in e.items() if k != "life"} for e in BASE["entities.json"]]},
    "no concepts": without(BASE, **{"entities.json": lambda e: e["type"] != "Concept"}),
    "no links": {**BASE, "edges.json": []},
}


def finite(value) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(finite(v) for v in value.values())
    if isinstance(value, list):
        return all(finite(v) for v in value)
    return True


@pytest.mark.parametrize("name", ARCHIVES)
def test_every_view_gives_a_result_or_a_reason(name):
    files = view_files(ARCHIVES[name], settings(), encode)
    assert sorted(files) == sorted(FILES)
    for file, data in files.items():
        value = json.loads(data)                      # strict JSON: the browser can parse it
        assert finite(value) and "contract" in value
        if "unavailable" in value:
            assert value["unavailable"]["reason"]


def test_what_each_small_archive_cannot_show():
    def status(name):
        data = {f: json.loads(v) for f, v in view_files(ARCHIVES[name], settings(), encode).items()}
        manifest = capabilities({**ARCHIVES[name], "summary.json": {}, **data}, set(data))
        return {view: row["available"] for view, row in manifest["views"].items()}, manifest

    views, manifest = status("empty")
    assert not any(views.values())
    assert manifest["features"]["audio"] == {"available": False, "count": 0, "of": 0}
    assert "too few concepts" in manifest["views"]["atlas"]["reason"]
    views, _ = status("single episode")
    assert views["atlas"] is False and views["centuries"] and views["genealogy"]
    views, manifest = status("no lifetimes")
    assert views["centuries"] is False and views["concepts-in-time"] is False and views["atlas"]
    assert manifest["views"]["centuries"]["reason"] == "no person with a known lifetime is named"
    views, _ = status("no links")
    assert views["genealogy"] is False and views["atlas"]


def test_an_area_with_no_share_is_null_not_minus_infinity():
    data = json.loads(view_files(ARCHIVES["single episode"], settings(), encode)["fingerprints.json"])
    values = [a[basis] for p in data["people"].values() for a in p["areas"] for basis in ("archive", "episodes")]
    assert None in values and all(v is None or math.isfinite(v) for v in values)


def test_app_data_is_strict_json():
    with pytest.raises(ValueError):
        encode_json({"x": float("nan")})
    with pytest.raises(ValueError):
        encode_json({"x": -math.inf})


def test_the_contextual_grading_says_whether_it_could_be_made():
    def contextual(edges, unknown):
        return capabilities({"entities.json": [], "passages.json": [], "episodes.json": [], "edges.json": edges,
                             "summary.json": {"co_discussed_classes": {"unknown": unknown}}}, set())["features"]["contextual"]
    graded = contextual([{"kind": "co_discussed", "gaps": [0]}, {"kind": "co_discussed", "gaps": [None]}], 1)
    legacy = contextual([{"kind": "co_discussed"}], 0)
    assert graded == {"available": True, "basis": "sentence_gaps", "pairs": 2, "without_gaps": 1, "unknown": 1}
    assert legacy == {"available": False, "basis": "legacy_export", "pairs": 1, "without_gaps": 1, "unknown": 1}
    assert contextual([], 0) == {"available": False, "basis": "no_pairs", "pairs": 0, "without_gaps": 0, "unknown": 0}


def test_the_contract_names_the_subject_only_when_the_settings_give_one():
    from spoken_record.views.common import Archive, contract
    archive = Archive(BASE)
    assert contract("fingerprints.json", archive, "philosophy")["describes"] == (
        "the areas of philosophy a thinker is discussed with, against what their own episodes would lead one to expect")
    assert contract("fingerprints.json", archive)["describes"].startswith("the areas a thinker is discussed with")
