"""Records the pipeline as it stands, so a later run on another podcast can show what it used.

The record (JSON) holds the code version (commit, and the hash of every file that differs from it),
the Python packages and models with their revisions, every settings file a corpus config names with
its hash and its responsibility (corpus, domain, application or method, as in
docs/architecture/pipeline.md), the ontology and shapes, and the build the settings were checked on.
With --archive it also writes the code and settings themselves as a tar.gz, so the snapshot can be
restored even if the working tree changes later.

    .venv/bin/python scripts/freeze_pipeline.py --corpus config/hop.json \\
        --build <root>/data/builds/hop-p4-251-h --out docs/quality/phase-5-freeze.json \\
        --archive notes/quality/phase5-freeze/pipeline.tar.gz
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

# Which part of the system each step's settings belong to (docs/architecture/pipeline.md, ADR-0024).
ROLES = {
    "segment": "method", "extract": "domain", "resolve": "method", "refine": "method",
    "refine_episode": "method", "link": "domain", "coreference": "method", "relations": "domain",
    "verify": "domain", "discover": "method", "enrich": "method", "web": "application",
    "filters": "method", "search": "method", "views": "domain", "predicates": "domain",
    "discourse": "method",
}
# What the master plan (5.2) asks to record, and the settings that hold it.
CONTENTS = {
    "extraction thresholds": ["extract", "relations", "link"],
    "verification rules": ["verify", "discourse"],
    "normalisation settings": ["segment", "resolve", "refine", "refine_episode", "filters"],
    "predicate vocabulary": ["predicates"],
    "analytical configuration": ["views", "discover", "search"],
    "presentation": ["web"],
}
SNAPSHOT = ["src", "config", "schema", "scripts", "tests", "pyproject.toml", "web/src", "web/scripts",
            "web/package.json", "web/package-lock.json"]
SKIP = {"__pycache__", "node_modules", ".DS_Store"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def files(paths: list[str]) -> list[Path]:
    found = []
    for name in paths:
        path = Path(name)
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found += [p for p in sorted(path.rglob("*")) if p.is_file() and not SKIP & set(p.parts)]
    return sorted(found)


def models(settings: dict) -> list[dict]:
    """Every model a settings file names: a ``*repo_id`` key with its ``*revision``."""
    found = []
    for key, value in settings.items():
        if key.endswith("repo_id") and isinstance(value, str):
            prefix = key[: -len("repo_id")]
            found.append({"repo_id": value, "revision": settings.get(prefix + "revision"), "key": key})
    for key in ("lemmatizer", "parser"):
        if isinstance(settings.get(key), str):
            found.append({"spacy_model": settings[key], "version": settings.get(key + "_version"), "key": key})
    for value in settings.values():
        if isinstance(value, dict):
            found += models(value)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()

    corpus = json.loads(args.corpus.read_text())
    steps = {}
    model_rows = []
    for step, name in sorted(corpus["steps"].items()):
        path = Path(name)
        settings = json.loads(path.read_text())
        steps[step] = {"file": name, "sha256": sha256(path), "role": ROLES.get(step, "unclassified")}
        for extra in ("labels_config", "aliases"):
            if isinstance(settings.get(extra), str) and Path(settings[extra]).is_file():
                steps[step][extra] = {"file": settings[extra], "sha256": sha256(Path(settings[extra]))}
        model_rows += [{"step": step, **row} for row in models(settings)]
    profile = Path(corpus["profile"])

    head = git("rev-parse", "HEAD")
    changed = [line[3:] for line in git("status", "--porcelain", "--untracked-files=all").splitlines()]
    snapshot = files(SNAPSHOT)
    in_snapshot = {p.as_posix() for p in snapshot}
    manifest = json.loads((args.build / "manifest.json").read_text())
    code_root = Path("src/spoken_record")
    code = {p.relative_to(code_root).as_posix(): sha256(p) for p in sorted(code_root.rglob("*.py"))}

    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code": {
            "commit": head, "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "uncommitted_files": len(changed),
            "uncommitted": {name: sha256(Path(name)) for name in sorted(changed) if name in in_snapshot},
            "deleted": sorted(name for name in changed if not Path(name).exists()),
            "note": "the pipeline is the commit plus the uncommitted files of the snapshot, listed with "
                    "their hashes; uncommitted files outside the snapshot (notes, logs) are not part of it",
        },
        "runtime": {"python": sys.version.split()[0], "platform": platform.platform(),
                    "packages": sorted(f"{d.metadata['Name']}=={d.version}" for d in metadata.distributions())},
        "models": model_rows,
        "corpus": {"file": args.corpus.as_posix(), "sha256": sha256(args.corpus), "corpus_id": corpus["corpus_id"],
                   "profile": {"file": profile.as_posix(), "sha256": sha256(profile)},
                   "merge_by_wikidata": corpus.get("merge_by_wikidata", []),
                   "title_fields": corpus.get("title_fields", [])},
        "steps": steps,
        "contents": {item: [steps[s]["file"] for s in names if s in steps] for item, names in CONTENTS.items()},
        "ontology": {p.as_posix(): sha256(p) for p in files(["src/spoken_record/semantic/ontology"])},
        "semantic_settings": {p.as_posix(): sha256(p) for p in sorted(Path("config").glob("semantic.*.json"))},
        "checked_on": {"build": args.build.name, "manifest_sha256": sha256(args.build / "manifest.json"),
                       "package_version": manifest.get("package_version"),
                       # Differences between the code and settings recorded here and those the build
                       # ran with; empty lists mean the frozen pipeline is the one that made the build.
                       "code_differs": sorted(name for name in set(code) | set(manifest.get("code_sha256", {}))
                                              if code.get(name) != manifest.get("code_sha256", {}).get(name)),
                       "settings_differ": sorted(name for name, digest in manifest.get("settings_sha256", {}).items()
                                                 if not Path(name).is_file() or sha256(Path(name)) != digest)},
        "snapshot": {"files": len(snapshot), "sha256": {p.as_posix(): sha256(p) for p in snapshot}},
    }
    if args.archive:
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(args.archive, "w:gz") as tar:
            for path in snapshot:
                tar.add(path, arcname=path.as_posix(), recursive=False)
        record["snapshot"]["archive"] = {"file": args.archive.as_posix(), "sha256": sha256(args.archive)}
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{args.out}: {len(snapshot)} files, {len(model_rows)} models, {len(steps)} steps, "
          f"{len(record['code']['uncommitted'])} uncommitted files hashed")


if __name__ == "__main__":
    main()
