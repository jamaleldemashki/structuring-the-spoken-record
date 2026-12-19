"""Process one episode in a throwaway workspace and measure it. Read-only for the project.

Copies the configs, one transcript, the metadata and the audit into WORKSPACE (which must not exist),
then runs the episode layer there with an empty model cache, in up to four phases:

    fail      inject an NLI failure, to see what a crash leaves behind
    run       process the episode (recovering from the failed run)
    rerun     process again; nothing should be redone
    warm      invalidate only the graph part and redo it from the model cache

Finally it compares every part file with the project's own episode folder (determinism).
The project's data/, caches and episode folders are never written.

    python scripts/isolated_episode_run.py "HoP 276" /tmp/iso
    /usr/bin/time -l python scripts/isolated_episode_run.py "HoP 276" /tmp/iso   (peak memory)
"""

import argparse
import json
import resource
import shutil
import time
from pathlib import Path

from spoken_record.cache import Cache
from spoken_record.corpus import load_corpus, select_episodes
from spoken_record.episodes import Models, episode_dir, update_episode


def prepare(project: Path, workspace: Path, corpus_name: str, selection: str):
    corpus, setup = load_corpus(project, corpus_name)
    chosen = select_episodes(setup, corpus.episode_codes, selection)
    if len(chosen) != 1:
        raise SystemExit(f"select exactly one episode, got {len(chosen)}")
    workspace.mkdir(parents=True)
    shutil.copytree(project / "config", workspace / "config")
    for name in (corpus.metadata, corpus.audit, corpus.quarantine):
        if name:
            (workspace / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(project / name, workspace / name)
    source = Path(chosen[0].source_path)
    (workspace / source).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(project / source, workspace / source)
    return chosen[0]


def phase(workspace: Path, corpus_name: str, selection: str, name: str) -> dict:
    corpus, setup = load_corpus(workspace, corpus_name)
    selected = select_episodes(setup, corpus.episode_codes, selection)[0]
    folder = episode_dir(workspace, setup.corpus_id, setup, selected.source_path)
    if name == "warm":
        manifest = json.loads((folder / "manifest.json").read_text())
        manifest["parts"]["graph"]["key"] = "invalidated-for-measurement"
        (folder / "manifest.json").write_text(json.dumps(manifest))
    cache = Cache(workspace / "data/cache/models.sqlite")
    loaders = {}
    if name == "fail":
        def broken(*args, **kwargs):
            raise RuntimeError("injected NLI failure")
        loaders["nli"] = broken
    started, error, report = time.perf_counter(), None, None
    try:
        report = update_episode(workspace, corpus, setup, selected, Models(workspace, corpus, cache, loaders))
    except Exception as exc:  # the failure phase expects one
        error = repr(exc)
    cache.close()
    return {"phase": name, "wall_s": round(time.perf_counter() - started, 1), "error": error,
            "redone": report and report["redone"], "seconds": report and report["seconds"],
            "cache_hits": cache.hits, "cache_misses": cache.misses,
            "manifest_written": (folder / "manifest.json").exists(),
            "peak_rss_gb_so_far": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e9, 2)}


def compare(project: Path, workspace: Path, corpus_name: str, selection: str) -> dict:
    result = {}
    for root in (workspace, project):
        corpus, setup = load_corpus(root, corpus_name)
        selected = select_episodes(setup, corpus.episode_codes, selection)[0]
        result[root] = json.loads((episode_dir(root, setup.corpus_id, setup, selected.source_path)
                                   / "manifest.json").read_text())["parts"]
    mine, theirs = result[workspace], result[project]
    return {part: {"key_equal": mine[part]["key"] == theirs.get(part, {}).get("key"),
                   "files_equal": sum(mine[part]["files"][f] == theirs.get(part, {}).get("files", {}).get(f)
                                      for f in mine[part]["files"]),
                   "files": len(mine[part]["files"])} for part in mine}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("selection", help='one episode, for example "HoP 276"')
    parser.add_argument("workspace", type=Path, help="a new folder outside the project")
    parser.add_argument("--corpus", default="config/hop.json")
    parser.add_argument("--phases", default="fail,run,rerun,warm")
    args = parser.parse_args()
    project, workspace = Path(".").resolve(), args.workspace.resolve()
    if workspace == project or project in workspace.parents:
        raise SystemExit("the workspace must be outside the project")
    if workspace.exists():
        raise SystemExit(f"{workspace} exists; give a new folder")
    prepare(project, workspace, args.corpus, args.selection)
    for name in args.phases.split(","):
        print(json.dumps(phase(workspace, args.corpus, args.selection, name)))
    print(json.dumps({"determinism": compare(project, workspace, args.corpus, args.selection)}))


if __name__ == "__main__":
    main()
