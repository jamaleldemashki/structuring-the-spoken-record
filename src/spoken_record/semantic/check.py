"""Check a semantic export: load it into an embedded store, validate it with the shapes, ask the
competency questions and compare their answers with graph.json. The results go into report.json
under "check".

The store is an Oxigraph store on disk in a temporary folder, removed afterwards. Held in memory,
the HoP archive takes about 3 GB; on disk the operating system keeps what the queries need in its
file cache, which leaves room on a machine with 8 GB.
"""

from __future__ import annotations

import gzip
import json
import shutil
import tempfile
from pathlib import Path
from time import perf_counter

TURTLE_FILES = ("ontology.ttl", "vocabulary.ttl")


def load_store(out: Path, path: Path | None = None, layers: list[str] | None = None):
    """All files of the export in one Oxigraph store, in memory or, with `path`, on disk. The
    N-Triples are streamed from the gzip files."""
    import pyoxigraph

    store = pyoxigraph.Store(str(path)) if path is not None else pyoxigraph.Store()
    for name in TURTLE_FILES:
        store.bulk_load(path=str(out / name), format=pyoxigraph.RdfFormat.TURTLE)
    report = json.loads((out / "report.json").read_bytes())
    for layer, row in sorted(report["layers"].items()):
        if layers is None or layer in layers:
            with gzip.open(out / row["file"], "rb") as handle:
                store.bulk_load(input=handle, format=pyoxigraph.RdfFormat.N_TRIPLES)
    return store


def folder_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def check_export(out: Path, progress=print) -> dict:
    from spoken_record.semantic import peak_memory_bytes
    from spoken_record.semantic.queries import run
    from spoken_record.semantic.shapes import close_types, oxigraph_results
    from spoken_record.semantic.source import open_build

    report = json.loads((out / "report.json").read_bytes())
    folder = Path(tempfile.mkdtemp(prefix="spoken-record-store-"))
    try:
        progress("load")
        started = perf_counter()
        store = load_store(out, folder / "store")
        store.flush()
        loaded = {"kind": "Oxigraph on disk", "seconds": round(perf_counter() - started, 3), "quads": len(store)}
        started = perf_counter()
        loaded["type_closure_added"] = close_types(store)
        loaded["type_closure_seconds"] = round(perf_counter() - started, 3)
        store.flush()
        loaded["disk_bytes"] = folder_bytes(folder)
        progress("shapes")
        started = perf_counter()
        shapes = oxigraph_results(store)
        violations = [{k: v for k, v in r.items() if k != "_nodes"} for r in shapes if r["results"]]
        validation = {"engine": "shapes.ttl as SPARQL in Oxigraph (shapes.py)", "constraints": len(shapes),
                      "conforms": not violations, "violations": violations,
                      "seconds": round(perf_counter() - started, 3),
                      "slowest": sorted(({"shape": r["shape"], "message": r["message"], "seconds": r["seconds"]}
                                         for r in shapes), key=lambda r: -r["seconds"])[:5]}
        progress("questions")
        origin = report["predicates"]["origin"]
        source = open_build(Path(report["root"]), Path(report["build_path"]),
                            None if origin.startswith("settings/") else Path(origin))
        started = perf_counter()
        questions = run(store, source, report["base_iri"])
        del store
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    report["check"] = {"store": loaded, "validation": validation, "questions": questions,
                       "questions_seconds": round(perf_counter() - started, 3), "peak_memory_bytes": peak_memory_bytes()}
    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report["check"]
