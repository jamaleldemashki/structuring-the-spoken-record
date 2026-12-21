"""What the semantic export reads: one immutable build, its settings copies and the episode folders
it was made from.

Everything comes from the same records the app data comes from (graph.json and the build's
records), plus the episode records graph.json does not carry (sentences, source segments,
speakers, mention ids). An episode folder is only read when it is still the folder the build
read (validate.folder_unchanged), and only files whose hash matches the folder's manifest.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from spoken_record.adapters.base import sha256
from spoken_record.ingestion import read_jsonl


@dataclass
class BuildSource:
    root: Path
    build: Path
    manifest: dict
    graph: dict
    corpus: object
    setup: object
    web: object
    registry: object
    registry_bytes: bytes
    registry_origin: str
    selection: list[dict]
    folders: list[Path]
    settings_bytes: dict[str, bytes] = field(default_factory=dict)

    def rows(self, name: str) -> list[dict]:
        path = self.build / name
        return read_jsonl(path) if path.is_file() else []


def open_build(root: Path, build: Path, predicates: Path | None = None) -> BuildSource:
    """The build and its settings. The predicate registry is the build's own copy; an older build
    made before the registry existed takes one from `predicates`, which must agree with the
    settings the build was made with."""
    from spoken_record.corpus import CorpusConfig, StepConfigs
    from spoken_record.episodes import episode_dir
    from spoken_record.ingestion import IngestSetup
    from spoken_record.predicates import PredicateRegistry, load_problems
    from spoken_record.validate import folder_unchanged
    from spoken_record.web_models import WebExportConfig

    root, build = root.resolve(), build.resolve()
    manifest = json.loads((build / "manifest.json").read_bytes())
    if manifest.get("stage") != "corpus_build" or manifest.get("status") != "complete":
        raise ValueError("not a complete corpus build")
    for name, digest in manifest["artifact_sha256"].items():
        if sha256((build / name).read_bytes()) != digest:
            raise ValueError(f"build file changed after it was written: {name}")
    settings = manifest["settings"]

    def setting(path: str) -> bytes:
        return (build / "settings" / path).read_bytes()

    corpus_path = build / "settings" / settings["corpus"]
    corpus = CorpusConfig.model_validate_json(corpus_path.read_bytes())
    setup = IngestSetup(root, corpus.model_dump(), corpus_path)
    steps = StepConfigs.model_validate({k: v for k, v in settings.items() if k != "corpus"})
    if steps.predicates:
        registry_bytes, origin, read = setting(steps.predicates), f"settings/{steps.predicates}", setting
    elif predicates is not None:
        registry_bytes, origin = predicates.read_bytes(), str(predicates)
        steps = steps.model_copy(update={"predicates": "given"})

        def read(path: str) -> bytes:
            return registry_bytes if path == "given" else setting(path)
    else:
        raise ValueError("the build has no predicate registry: give one with --predicates")

    if found := load_problems(read, steps):
        raise ValueError("the predicate registry and the settings of the build disagree: " + "; ".join(found))
    selection = json.loads((build / "selection.json").read_bytes())["episodes"]
    folders = [episode_dir(root, corpus.corpus_id, setup, row["source_path"]) for row in selection]
    changed = [row["code"] or row["source_path"] for row, folder in zip(selection, folders)
               if not folder_unchanged(root, corpus, setup, folder, row["episode_folder_sha256"])]
    if changed:
        raise ValueError("a later build updated the episode folders of " + ", ".join(changed[:5])
                         + (" and more" if len(changed) > 5 else "") + "; export a build made from the current folders")
    return BuildSource(root=root, build=build, manifest=manifest, graph=json.loads((build / "graph.json").read_bytes()),
                       corpus=corpus, setup=setup, web=WebExportConfig.model_validate_json(setting(settings["web"])),
                       registry=PredicateRegistry.model_validate_json(registry_bytes), registry_bytes=registry_bytes,
                       registry_origin=origin, selection=selection, folders=folders,
                       settings_bytes={path: setting(path) for path in manifest["settings_sha256"]})


EPISODE_FILES = ("episode.json", "transcript.json", "segments.jsonl", "passages.jsonl", "mentions.jsonl", "sentences.jsonl")


def episode_records(folder: Path) -> dict:
    """The records of one episode folder the export needs, each checked against the folder's
    manifest. A folder made before the sentence part has no sentences."""
    manifest = json.loads((folder / "manifest.json").read_bytes())
    digests = {name: digest for part in manifest["parts"].values() for name, digest in part["files"].items()}
    out = {}
    for name in EPISODE_FILES:
        if name not in digests:
            out[name] = None
            continue
        data = (folder / name).read_bytes()
        if sha256(data) != digests[name]:
            raise ValueError(f"episode file changed after it was written: {folder.name}/{name}")
        out[name] = json.loads(data) if name.endswith(".json") else [json.loads(line) for line in data.splitlines() if line.strip()]
    return out
