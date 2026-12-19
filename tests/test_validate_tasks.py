"""The task validator on a tiny invented build: answers are derived, and wrong expectations fail."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("validate_tasks", Path(__file__).parents[1] / "scripts" / "validate_tasks.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


def occ(*pids):
    return [{"passage_id": p} for p in pids]


def write_build(folder: Path):
    ents = [
        {"id": "a", "label": "Alpha", "aliases": [], "type": "Person", "mention_count": 3, "episode_ids": ["e1"], "occurrences": occ("p1", "p2"), "life": {"start": 900}},
        {"id": "b", "label": "Beta", "aliases": [], "type": "Person", "mention_count": 2, "episode_ids": ["e1", "e2"], "occurrences": occ("p2", "p3"), "life": {"start": 1100}},
        {"id": "c", "label": "Gamma", "aliases": [], "type": "Concept", "mention_count": 2, "episode_ids": ["e2"], "occurrences": occ("p3")},
        {"id": "d", "label": "Delta", "aliases": [], "type": "Person", "mention_count": 1, "episode_ids": ["e2"], "occurrences": occ("p4"), "life": {"start": 1000}},
    ]
    edges = [
        {"id": "r1", "kind": "relation", "label": "criticized", "source": "a", "target": "b", "evidence": ["p2"], "status": "nli_supported"},
        {"id": "c1", "kind": "co_discussed", "source": "a", "target": "b", "evidence": ["p2"]},
        {"id": "c2", "kind": "co_discussed", "source": "b", "target": "c", "evidence": ["p3"]},
        {"id": "c3", "kind": "co_discussed", "source": "c", "target": "d", "evidence": ["p4"]},
    ]
    passages = [{"id": f"p{i}", "episode_id": "e1" if i < 3 else "e2", "index": i - 1, "text": ""} for i in range(1, 5)]
    episodes = [{"id": "e1", "code": "EP 1", "audio_url": "x"}, {"id": "e2", "code": "EP 2", "audio_url": None}]
    related = [{"source": "p1", "target": "p3", "rank": 1, "score": 0.5, "shared_entity_ids": []}]
    for name, data in [("entities.json", ents), ("edges.json", edges), ("passages.json", passages), ("episodes.json", episodes),
                       ("related.json", related), ("site.json", {"archive_id": "test"})]:
        (folder / name).write_text(json.dumps(data))


def run(tmp_path, checks):
    write_build(tmp_path)
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"task_checks": checks}))
    return vt.main(["x", str(cfg), str(tmp_path)])


def test_answerable_tasks_pass_and_derive_answers(tmp_path, capsys):
    status = run(tmp_path, [
        {"task": "T1", "check": "entity", "label": "alpha", "min_passages": 2},
        {"task": "T2", "check": "relation", "source": "Alpha", "target": "Beta"},
        {"task": "T3", "check": "co_discussed_only", "a": "Beta", "b": "Gamma"},
        {"task": "T4", "check": "connection", "a": "Alpha", "b": "Delta", "max_steps": 3},
        {"task": "T5", "check": "lived_before", "year": 1050, "type": "Person", "min": 2},
        {"task": "T7", "check": "related_passage", "entity": "Alpha", "episode": "EP 1"},
    ])
    out = capsys.readouterr().out
    assert status == 0
    assert "Alpha criticized Beta" in out
    assert "Alpha - Beta - Gamma - Delta" in out
    assert "Alpha (900)" in out and "Delta (1000)" in out and "Beta (1100)" not in out
    assert "EP 2, passage 3" in out


def test_wrong_expectations_fail(tmp_path, capsys):
    status = run(tmp_path, [
        {"task": "T3", "check": "co_discussed_only", "a": "Alpha", "b": "Beta"},
        {"task": "T4", "check": "connection", "a": "Alpha", "b": "Delta", "max_steps": 2},
        {"task": "T1", "check": "entity", "label": "Nobody"},
        {"task": "T6", "check": "profile_top_area", "label": "Alpha"},
    ])
    out = capsys.readouterr().out
    assert status == 1
    assert out.count("FAIL") == 4


def test_split_edge_files_are_joined(tmp_path, capsys):
    write_build(tmp_path)
    edges = json.loads((tmp_path / "edges.json").read_text())
    (tmp_path / "edges.part-1.json").write_text(json.dumps(edges[:2]))
    (tmp_path / "edges.part-2.json").write_text(json.dumps(edges[2:]))
    (tmp_path / "edges.json").write_text(json.dumps({"split_parts": ["edges.part-1.json", "edges.part-2.json"]}))
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"task_checks": [{"task": "T4", "check": "connection", "a": "Alpha", "b": "Delta"}]}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 0
    assert "Alpha - Beta - Gamma - Delta" in capsys.readouterr().out


def test_a_label_repeated_as_alias_names_one_item(tmp_path, capsys):
    write_build(tmp_path)
    ents = json.loads((tmp_path / "entities.json").read_text())
    ents[0]["aliases"] = ["Alpha", "ALPHA"]
    (tmp_path / "entities.json").write_text(json.dumps(ents))
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"task_checks": [{"task": "T1", "check": "entity", "label": "Alpha"}]}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 0


def ambiguous_build(tmp_path):
    write_build(tmp_path)
    ents = json.loads((tmp_path / "entities.json").read_text())
    ents.append({"id": "a2", "label": "Alpha", "aliases": [], "type": "School", "mention_count": 1, "episode_ids": ["e2"],
                 "occurrences": occ("p4")})
    ents.append({"id": "a3", "label": "Alpha", "aliases": [], "type": "Person", "mention_count": 1, "episode_ids": ["e2"],
                 "occurrences": occ("p4")})
    (tmp_path / "entities.json").write_text(json.dumps(ents))


def test_an_ambiguous_label_fails_with_the_candidates_and_a_pin_or_type_resolves_it(tmp_path, capsys):
    ambiguous_build(tmp_path)
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"task_checks": [{"task": "T1", "check": "entity", "label": "Alpha"}]}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "names 3 items" in out and "a2 School" in out and "Pin one with an id" in out
    # A type alone still leaves two persons; the id decides.
    cfg.write_text(json.dumps({"task_checks": [{"task": "T1", "check": "entity", "label": "Alpha", "type": "Person"}]}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 1
    cfg.write_text(json.dumps({"task_checks": [{"task": "T1", "check": "entity", "label": "Alpha", "type": "School"},
                                               {"task": "T2", "check": "relation", "source": "Alpha", "source_id": "a",
                                                "target": "Beta"}]}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 0
    assert "(School) is in 1 passages" in capsys.readouterr().out


def test_pins_come_from_a_separate_file_and_a_wrong_id_fails(tmp_path, capsys):
    ambiguous_build(tmp_path)
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"task_checks": [{"task": "T2", "check": "relation", "source": "alpha", "target": "Beta"}]}))
    pins = tmp_path / "pins.json"
    pins.write_text(json.dumps({"pins": {"Alpha": {"id": "a"}}}))
    assert vt.main(["x", str(cfg), str(tmp_path), "--pins", str(pins)]) == 0
    pins.write_text(json.dumps({"pins": {"Alpha": {"id": "b"}}}))
    assert vt.main(["x", str(cfg), str(tmp_path), "--pins", str(pins)]) == 1
    assert "which the label does not name" in capsys.readouterr().out


def test_weak_pairs_are_left_out_as_in_the_app(tmp_path, capsys):
    write_build(tmp_path)
    edges = json.loads((tmp_path / "edges.json").read_text())
    for e in edges:
        if e["kind"] == "co_discussed":
            e["gaps"] = [0]
    edges[3]["gaps"] = [2]          # Gamma and Delta: one passage, sentences apart, so weak
    (tmp_path / "edges.json").write_text(json.dumps(edges))
    cfg = tmp_path / "study.json"
    checks = [{"task": "T4", "check": "connection", "a": "Alpha", "b": "Delta"},
              {"task": "T3", "check": "co_discussed_only", "a": "Gamma", "b": "Delta"}]
    cfg.write_text(json.dumps({"task_checks": checks}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "no chain" in out and "only weakly" in out
    # With the rule's switch on in the export, as in the app, they count again.
    (tmp_path / "site.json").write_text(json.dumps({"archive_id": "test", "contextual": {"include_weak": True}}))
    assert vt.main(["x", str(cfg), str(tmp_path)]) == 0


def test_answers_are_written_with_their_build_and_compared(tmp_path, capsys):
    write_build(tmp_path)
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"task_checks": [{"task": "T5", "check": "lived_before", "year": 1050, "type": "Person"}]}))
    first = tmp_path / "first.json"
    assert vt.main(["x", str(cfg), str(tmp_path), "--json", str(first)]) == 0
    written = json.loads(first.read_text())
    assert written["archive_id"] == "test" and written["files_sha256"]["edges.json"] and written["results"][0]["ok"]
    ents = json.loads((tmp_path / "entities.json").read_text())
    ents[1]["life"] = {"start": 1000}
    (tmp_path / "entities.json").write_text(json.dumps(ents))
    capsys.readouterr()
    vt.main(["x", str(cfg), str(tmp_path), "--against", str(first)])
    out = capsys.readouterr().out
    assert "changed T5" in out and "1 answers differ" in out
