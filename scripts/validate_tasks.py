"""Check evaluation tasks against a web export, and print the expected answers.

The tasks of a study (config/research.*.json, "task_checks") name topics and relations by their
labels. This script checks that each task can be answered from the build participants will use and
derives the answer from the data, so the protocol never relies on remembered or invented facts:

    .venv/bin/python scripts/validate_tasks.py config/research.cycle3.json web/public/data \
        [--pins pins.json] [--json answers.json] [--against earlier-answers.json]

Exit status 1 if any task cannot be answered. Run it again on every new build before sessions:
the answers are derived from that build and change with it. ``--json`` writes them with the build
they came from and the hash of every file read; ``--against`` lists the answers that differ from
those written for another build.

A topic is named by its label (or an alias). Where a label is ambiguous, a check may pin the item
with ``<role>_id`` (``id`` for a check with a ``label``) and narrow it with ``<role>_type``
(``type``). The pin never changes what a task asks; it only says which item the label means. A
deployed study config is not edited for this: ``--pins`` reads the pins from a separate file,
``{"pins": {"<label>": {"id": ..., "type": ...}}}``, applied wherever a check uses that label.

Links follow the app: "discussed together" pairs that the app leaves out unless its filter is
switched on (weak pairs, ADR-0021) are not used for chains or for "discussed together only".
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spoken_record.contextual import ContextualPolicy, eligible, summarize  # noqa: E402
from spoken_record.web_export import read_joined  # noqa: E402


def load(folder: Path, name: str, key: str):
    """A data file, joined again if the export split it into parts."""
    data = json.loads(read_joined(folder, name))
    return data if isinstance(data, list) else data.get(key, data)


READ = ("entities.json", "edges.json", "passages.json", "episodes.json", "related.json", "fingerprints.json",
        "site.json", "summary.json")


class Build:
    def __init__(self, folder: Path):
        self.folder = folder
        self.site = json.loads((folder / "site.json").read_text())
        self.entities = load(folder, "entities.json", "entities")
        self.passages = {p["id"]: p for p in load(folder, "passages.json", "passages")}
        self.episodes = {e["id"]: e for e in load(folder, "episodes.json", "episodes")}
        self.related = load(folder, "related.json", "related")
        self.profiles = json.loads(read_joined(folder, "fingerprints.json")) if (folder / "fingerprints.json").exists() else None
        self.by_id = {e["id"]: e for e in self.entities}
        self.by_label: dict[str, dict[str, dict]] = defaultdict(dict)
        for e in self.entities:
            # Keyed by id: a label repeated among the aliases still names one item.
            for name in [e["label"], *e.get("aliases", [])]:
                self.by_label[name.casefold()][e["id"]] = e
        # The links the app draws from: named relations, and the "discussed together" pairs its
        # rule lets through with the filters at their defaults (an export without sentence gaps
        # lets every pair through).
        policy = ContextualPolicy(**self.site.get("contextual", {}))
        episode_of = {pid: p["episode_id"] for pid, p in self.passages.items()}
        self.weak = set()
        self.edges = []
        for x in load(folder, "edges.json", "edges"):
            if x["kind"] == "co_discussed" and not policy.include_weak:
                evidence = self.evidence(x)
                if not eligible(summarize(evidence, x.get("gaps") or [None] * len(evidence), episode_of), policy):
                    self.weak.add(frozenset((x["source"], x["target"])))
                    continue
            self.edges.append(x)
        self.adjacent: dict[str, set[str]] = defaultdict(set)
        for x in self.edges:
            self.adjacent[x["source"]].add(x["target"])
            self.adjacent[x["target"]].add(x["source"])

    def entity(self, label: str, pinned: str | None = None, kind: str | None = None) -> dict:
        """The one item a label names, optionally pinned by id or narrowed by type."""
        names = self.by_label.get(label.casefold(), {})
        if pinned:
            if pinned not in self.by_id:
                raise ValueError(f'"{label}": no item {pinned} in this build')
            if pinned not in names:
                raise ValueError(f'"{label}": item {pinned} is "{self.by_id[pinned]["label"]}", which the label does not name')
            return self.by_id[pinned]
        found = list(names.values())
        if kind:
            found = [e for e in found if e["type"] == kind]
        exact = [e for e in found if e["label"].casefold() == label.casefold()]
        found = exact or found
        if len(found) != 1:
            listed = "; ".join(f'{e["id"]} {e["type"]} "{e["label"]}" {e.get("mention_count", 0)} mentions'
                               for e in sorted(found, key=lambda e: (-e.get("mention_count", 0), e["id"]))[:5])
            raise ValueError(f'"{label}"{f" ({kind})" if kind else ""} names {len(found)} items in this build'
                             + (f": {listed}. Pin one with an id." if found else ""))
        return found[0]

    pins: dict[str, dict] = {}

    def item(self, c: dict, role: str) -> dict:
        """The item a check names in one role: ``source``, ``a``, ``label``, ``entity`` ..."""
        prefix = "" if role == "label" else f"{role}_"
        pin = self.pins.get(c[role].casefold(), {})
        return self.entity(c[role], c.get(f"{prefix}id", pin.get("id")), c.get(f"{prefix}type", pin.get("type")))

    def in_order(self, pids) -> list[str]:
        """Passages in archive order (episode code, then position), so answers compare across builds."""
        return sorted(set(pids), key=lambda p: (self.episodes[self.passages[p]["episode_id"]]["code"], self.passages[p]["index"]))

    def where(self, pid: str) -> str:
        p = self.passages[pid]
        at = p.get("start_s")
        time = f" at {int(at) // 60}:{int(at) % 60:02d}" if isinstance(at, (int, float)) else ""
        return f'{self.episodes[p["episode_id"]]["code"]}, passage {p["index"] + 1}{time}'

    def between(self, a: dict, b: dict, kind: str) -> list[dict]:
        return [x for x in self.edges if x["kind"] == kind and {x["source"], x["target"]} == {a["id"], b["id"]}]

    @staticmethod
    def evidence(edge: dict) -> list[str]:
        return [v if isinstance(v, str) else v["passage_id"] for v in edge.get("evidence", [])]


def check_entity(b: Build, c: dict) -> list[str]:
    e = b.item(c, "label")
    pids = sorted({o["passage_id"] for o in e["occurrences"]})
    if len(pids) < c.get("min_passages", 1):
        raise ValueError(f'"{e["label"]}" is in {len(pids)} passages, fewer than {c.get("min_passages", 1)}')
    audio = sum(1 for p in pids if b.episodes[b.passages[p]["episode_id"]].get("audio_url"))
    return [f'"{e["label"]}" ({e["type"]}) is in {len(pids)} passages of {len(e["episode_ids"])} episodes; {audio} have audio.',
            "Any of: " + "; ".join(b.where(p) for p in b.in_order(pids))]


def check_relation(b: Build, c: dict) -> list[str]:
    s, t = b.item(c, "source"), b.item(c, "target")
    rel = b.between(s, t, "relation")
    if not rel:
        raise ValueError(f'no stated relation between "{s["label"]}" and "{t["label"]}"')
    out = []
    for x in sorted(rel, key=lambda x: (x["label"], x["source"], x["target"])):
        ev = b.evidence(x)
        if len(ev) < c.get("min_evidence", 1):
            raise ValueError(f'"{x["label"]}" has {len(ev)} passages of evidence')
        out.append(f'{b.by_id[x["source"]]["label"]} {x["label"]} {b.by_id[x["target"]]["label"]} '
                   f'({len(ev)} passages, status {x.get("status")}): ' + "; ".join(b.where(p) for p in b.in_order(ev)))
    co = b.between(s, t, "co_discussed")
    if co:
        out.append(f"Also discussed together in {len(b.evidence(co[0]))} passages.")
    return out


def check_co_discussed_only(b: Build, c: dict) -> list[str]:
    a, z = b.item(c, "a"), b.item(c, "b")
    if b.between(a, z, "relation"):
        raise ValueError(f'"{a["label"]}" and "{z["label"]}" have a stated relation; the task expects none')
    co = b.between(a, z, "co_discussed")
    if not co:
        hidden = frozenset((a["id"], z["id"])) in b.weak
        raise ValueError(f'"{a["label"]}" and "{z["label"]}" are '
                         + ("discussed together only weakly, a pair the app leaves out unless its filter is on" if hidden
                            else "not linked at all"))
    return [f'No stated relation; discussed together in {len(b.evidence(co[0]))} passages.']


def check_connection(b: Build, c: dict) -> list[str]:
    a, z = b.item(c, "a"), b.item(c, "b")
    prev = {a["id"]: None}
    queue = deque([a["id"]])
    while queue:
        u = queue.popleft()
        if u == z["id"]:
            break
        for v in sorted(b.adjacent[u]):
            if v not in prev:
                prev[v] = u
                queue.append(v)
    if z["id"] not in prev:
        raise ValueError(f'no chain between "{a["label"]}" and "{z["label"]}"')
    chain, u = [], z["id"]
    while u:
        chain.append(b.by_id[u]["label"])
        u = prev[u]
    steps = len(chain) - 1
    if steps > c.get("max_steps", 3):
        raise ValueError(f"the shortest chain has {steps} steps")
    middle = [m for m in b.adjacent[a["id"]] & b.adjacent[z["id"]]] if steps == 2 else []
    out = [f"Shortest chain, {steps} steps: " + " - ".join(reversed(chain))]
    if middle:
        out.append(f"{len(middle)} people or topics connect both directly, e.g. "
                   + ", ".join(sorted(b.by_id[m]["label"] for m in middle)[:6]))
    return out


def check_lived_before(b: Build, c: dict) -> list[str]:
    year, kind = c["year"], c.get("type")
    people = [e for e in b.entities if (not kind or e["type"] == kind) and isinstance(e.get("life"), dict)
              and isinstance(e["life"].get("start"), int) and e["life"]["start"] < year]
    if len(people) < c.get("min", 1):
        raise ValueError(f"only {len(people)} items with a known life start before {year}")
    people.sort(key=lambda e: -e["mention_count"])
    ancient = sum(1 for e in people if e["life"]["start"] < 0)
    medieval = [e for e in people if 500 <= e["life"]["start"] < year]
    return [f"{len(people)} with a known birth before {year} ({ancient} before the common era).",
            f"Born 500 to {year}: " + ", ".join(f'{e["label"]} ({e["life"]["start"]})' for e in medieval[:10])]


def check_profile_top_area(b: Build, c: dict) -> list[str]:
    if not b.profiles:
        raise ValueError("this build has no profiles (fingerprints.json)")
    e = b.item(c, "label")
    prof = b.profiles["people"].get(e["id"])
    if not prof:
        raise ValueError(f'"{e["label"]}" has no profile')
    areas = [(a["label"], p) for a, p in zip(b.profiles["areas"], prof["areas"]) if p["passages"] > 0]
    by_archive = sorted(areas, key=lambda x: -x[1]["archive"])
    by_weight = sorted(areas, key=lambda x: -x[1]["weight"])
    return [f'Most above the archive average: {by_archive[0][0]} (then {by_archive[1][0]}).',
            f'Largest share of the person\'s own passages: {by_weight[0][0]}. Based on {prof["passages"]} passages.']


def check_related_passage(b: Build, c: dict) -> list[str]:
    e = b.item(c, "entity")
    starts = [o["passage_id"] for o in e["occurrences"]
              if b.episodes[b.passages[o["passage_id"]]["episode_id"]]["code"] == c["episode"]]
    if not starts:
        raise ValueError(f'"{e["label"]}" is not in {c["episode"]}')
    start = sorted(set(starts))[0]
    rel = sorted((r for r in b.related if r["source"] == start), key=lambda r: r["rank"])
    other = [r for r in rel if b.passages[r["target"]]["episode_id"] != b.passages[start]["episode_id"]]
    if not other:
        raise ValueError(f"{b.where(start)} has no related passage in another episode")
    return [f"Start at {b.where(start)}.",
            "Related in other episodes: " + "; ".join(f'{b.where(r["target"])} (rank {r["rank"]})' for r in other[:3])]


CHECKS = {"entity": check_entity, "relation": check_relation, "co_discussed_only": check_co_discussed_only,
          "connection": check_connection, "lived_before": check_lived_before,
          "profile_top_area": check_profile_top_area, "related_passage": check_related_passage}


def digest(folder: Path, name: str) -> str | None:
    """Hash of a data file as it was before splitting, so split and whole exports compare."""
    return hashlib.sha256(read_joined(folder, name)).hexdigest() if (folder / name).exists() else None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="validate_tasks.py", description=__doc__.strip().splitlines()[0])
    parser.add_argument("config", type=Path, help="study config with task_checks")
    parser.add_argument("data", type=Path, help="web data folder")
    parser.add_argument("--pins", type=Path, help="which item an ambiguous label means, kept apart from the study config")
    parser.add_argument("--json", type=Path, help="write the expected answers of this build")
    parser.add_argument("--against", type=Path, help="answers written for another build, to list what changed")
    args = parser.parse_args(argv[1:])
    config = json.loads(args.config.read_text())
    build = Build(args.data)
    if args.pins:
        build.pins = {label.casefold(): pin for label, pin in json.loads(args.pins.read_text())["pins"].items()}
    site = build.site
    print(f'Build: {site.get("archive_id")}, {len(build.episodes)} episodes, {len(build.entities)} items, '
          f'{len(build.weak)} weak pairs left out\n')
    failed, results = 0, []
    for c in config.get("task_checks", []):
        head = f'{c["task"]} [{c["check"]}]'
        try:
            lines = CHECKS[c["check"]](build, c)
            print(f"ok    {head}")
            for line in lines:
                print(f"      {line}")
            results.append({"check": c, "ok": True, "answer": lines})
        except (ValueError, KeyError) as err:
            failed += 1
            print(f"FAIL  {head}: {err}")
            results.append({"check": c, "ok": False, "error": str(err)})
    print(f"\n{len(config.get('task_checks', [])) - failed} answerable, {failed} not")
    if args.json:
        summary = json.loads(read_joined(args.data, "summary.json")) if (args.data / "summary.json").exists() else {}
        args.json.write_text(json.dumps({
            "config": str(args.config), "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
            "pins": str(args.pins) if args.pins else None, "pins_used": build.pins,
            "data": str(args.data), "archive_id": site.get("archive_id"), "summary": summary,
            "files_sha256": {name: digest(args.data, name) for name in READ},
            "contextual": site.get("contextual"), "results": results}, indent=1, ensure_ascii=False) + "\n")
    if args.against:
        earlier = {json.dumps(r["check"], sort_keys=True): r for r in json.loads(args.against.read_text())["results"]}
        changed = 0
        for r in results:
            before = earlier.get(json.dumps(r["check"], sort_keys=True))
            now = r.get("answer") or [r.get("error")]
            was = None if before is None else (before.get("answer") or [before.get("error")])
            if was != now:
                changed += 1
                print(f'\nchanged {r["check"]["task"]} [{r["check"]["check"]}]')
                for line in was or ["(not checked)"]:
                    print(f"  before  {line[:300]}")
                for line in now:
                    print(f"  now     {line[:300]}")
        print(f"\n{changed} answers differ from {args.against}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
