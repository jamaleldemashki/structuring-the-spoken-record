"""Semantic export of one corpus build: RDF with an OWL ontology, SHACL shapes, SPARQL competency
questions, and an Open Knowledge Format bundle.

    spoken-record semantic --build data/builds/hop-101-350 --settings config/semantic.hop-v1.json

It is a projection of an immutable build (ADR-0008, ADR-0028): it reads the same records the app
data comes from and writes export/<build id>-semantic/, never the build. It runs on its own
command, not inside `update`, so a build needs none of its libraries and takes no longer; the
same build always gives the same files (report.json lists their hashes).

    ontology.ttl      the shared ontology (classes and properties, no constraints)
    shapes.ttl        SHACL shapes for structural validation (shapes.py)
    vocabulary.ttl    the archive's entity types, predicates and facets (vocabulary.py)
    <layer>.nt.gz     instance data, one N-Triples file per layer (rdf.py)
    okf/              the Open Knowledge Format bundle (okf.py)
    report.json       what was read, what was written, how long it took
"""

from __future__ import annotations

import json
import resource
import shutil
import sys
from pathlib import Path
from time import perf_counter

from spoken_record.adapters.base import sha256

ONTOLOGY_DIR = Path(__file__).parent / "ontology"
EXPORT_VERSION = "semantic-export/1"


def peak_memory_bytes() -> int:
    """Largest resident size of this process so far (bytes on macOS, kilobytes on Linux)."""
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


def export_build(root: Path, build: Path, settings_path: Path, out: Path | None = None, *,
                 predicates: Path | None = None, okf: bool = True, progress=print) -> Path:
    from spoken_record.extraction_models import ExtractionConfig
    from spoken_record.semantic.rdf import Writer
    from spoken_record.semantic.settings import SemanticConfig
    from spoken_record.semantic.source import open_build
    from spoken_record.semantic.vocabulary import vocabulary

    started = perf_counter()
    settings_bytes = settings_path.read_bytes()
    config = SemanticConfig.model_validate_json(settings_bytes)
    source = open_build(root, build, predicates)
    build_id = source.manifest["build_id"]
    out = out or source.root / "export" / f"{build_id}-semantic"
    if out.exists():
        raise FileExistsError(out)
    out.mkdir(parents=True)
    seconds = {"read": round(perf_counter() - started, 3)}
    include_text = source.web.include_passage_text if config.include_text is None else config.include_text

    progress("rdf")
    step = perf_counter()
    writer = Writer(source, config.base_iri, include_text, out)
    layers = writer.write()
    extract = ExtractionConfig.model_validate_json(source.settings_bytes[source.manifest["settings"]["extract"]])
    labels = json.loads(source.settings_bytes[extract.labels_config]).get("labels", {})
    (out / "vocabulary.ttl").write_bytes(vocabulary(source, config.base_iri, labels))
    for name in ("spoken-record.ttl", "shapes.ttl"):
        if (ONTOLOGY_DIR / name).is_file():
            shutil.copyfile(ONTOLOGY_DIR / name, out / ("ontology.ttl" if name == "spoken-record.ttl" else name))
    seconds["rdf"] = round(perf_counter() - step, 3)

    bundle = None
    if okf:
        from spoken_record.semantic.okf import write_bundle
        progress("okf")
        step = perf_counter()
        bundle = write_bundle(source, config, writer, out / "okf")
        seconds["okf"] = round(perf_counter() - step, 3)

    files = sorted(p for p in out.rglob("*") if p.is_file())
    report = {"version": EXPORT_VERSION, "build": build_id, "root": str(source.root), "build_path": str(source.build),
              "build_manifest_sha256": sha256((source.build / "manifest.json").read_bytes()),
              "graph_sha256": source.manifest["artifact_sha256"]["graph.json"],
              "settings_sha256": sha256(settings_bytes),
              "predicates": {"origin": source.registry_origin, "version": source.registry.version,
                             "sha256": sha256(source.registry_bytes)},
              "base_iri": config.base_iri, "include_text": include_text,
              "layers": layers, "triples": sum(layer["triples"] for layer in layers.values()),
              "resources": dict(sorted(writer.counts.items())), "okf": bundle,
              "seconds": {**seconds, "total": round(perf_counter() - started, 3)},
              "peak_memory_bytes": peak_memory_bytes(),
              "files": {str(p.relative_to(out)): {"bytes": p.stat().st_size, "sha256": sha256(p.read_bytes())}
                        for p in files}}
    # Times and memory change from run to run; the files and counts do not.
    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return out
