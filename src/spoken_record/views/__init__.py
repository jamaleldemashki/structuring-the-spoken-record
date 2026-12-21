"""The analytical views of the app, computed from the app data (web_export.py).

    centuries          people by lifetime, joined when named together or by a stated relation
    genealogy          stated relations of descent and dispute between thinkers
    fingerprints       concepts placed in areas of philosophy, and each thinker's profile
    concepts-in-time   concepts over the periods of history, with tests of their context of use
    atlas              a terrain of concepts with regions, the other topics placed among them,
                       and the topics that bridge regions
    table              the thinkers most discussed with a concept, and their stated position on it

Each is a separate module with its own settings (views_models.py). The ones that use meaning take
an `encode` function (texts to unit vectors, the pinned MPNet model of the discovery step), so
they can be tested with a small fake encoder. Results refer to topics and passages by id: the
evidence behind every number can be opened in the app.
"""

import json

import numpy as np

from spoken_record.views.areas import fingerprints
from spoken_record.views.atlas import atlas
from spoken_record.views.centuries import centuries
from spoken_record.views.common import Archive, Unavailable, contract, unit
from spoken_record.views.genealogy import genealogy
from spoken_record.views.history import concepts_in_time
from spoken_record.views.table import table
from spoken_record.views_models import ViewsConfig

def view_encoder(cached):
    """An `encode` for build_views from a cached MPNet passage encoder (discovery.py)."""
    return lambda texts: [item["vector"] for item in cached.encode(list(texts))]


def view_files(data: dict, config: ViewsConfig, encode, memo=None) -> dict[str, bytes]:
    """The views as app data files, written the same way as the rest of the app data."""
    from spoken_record.web_export import encode as encode_json
    return {name: encode_json(value) for name, value in build_views(data, config, encode, memo).items()}


def read_app_data(files: dict[str, bytes]) -> dict:
    return {name: json.loads(files[name]) for name in ("entities.json", "passages.json", "episodes.json", "edges.json")}


def refresh_export(root, corpus_name: str, export) -> dict:
    """Compute the views again for an existing web export and record them in its manifest."""
    from spoken_record.adapters.base import sha256
    from spoken_record.build import config_of
    from spoken_record.cache import Cache, CachedEncoder
    from spoken_record.corpus import load_corpus
    from spoken_record.discovery import PassageEncoder
    from spoken_record.discovery_models import DiscoveryConfig
    from spoken_record.views_models import ViewsConfig as Settings

    corpus, _ = load_corpus(root, corpus_name)
    if not corpus.steps.views:
        raise ValueError(f"{corpus_name} names no views settings (steps.views)")
    config = config_of(root, Settings, corpus.steps.views)[0]
    discovery = config_of(root, DiscoveryConfig, corpus.steps.discover)[0]
    manifest_path = export / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    from spoken_record.web_export import read_joined
    data = read_app_data({name: read_joined(export / "data", name) for name in
                          ("entities.json", "passages.json", "episodes.json", "edges.json")})
    cache = Cache(root / "data/cache/models.sqlite")
    try:
        cached = CachedEncoder(cache, "mpnet-passage", {"repo_id": discovery.repo_id, "revision": discovery.revision,
                               "max_tokens": discovery.max_tokens, "batch_size": discovery.batch_size},
                               lambda: PassageEncoder(root, discovery))
        files = view_files(data, config, view_encoder(cached), cache)
    finally:
        cache.close()
    from spoken_record.build import capability_file
    present = {name.removeprefix("data/") for name in manifest["artifact_sha256"]}
    whole = {name: read_joined(export / "data", name) for name in
             ("entities.json", "passages.json", "episodes.json", "edges.json", "summary.json")}
    files["capabilities.json"] = capability_file({**{name: b"" for name in present}, **whole, **files})
    for name, content in files.items():
        (export / "data" / name).write_bytes(content)
        manifest["artifact_sha256"][f"data/{name}"] = sha256(content)
    manifest["views_settings"] = corpus.steps.views
    from spoken_record.ingestion import dump_json
    dump_json(manifest_path, manifest)
    return {name: len(content) for name, content in files.items()}


FILES = ("centuries.json", "genealogy.json", "fingerprints.json", "concepts-in-time.json", "atlas.json", "table.json")


def build_views(data: dict, config: ViewsConfig, encode, memo=None) -> dict:
    """The views' data by file name. `data` holds the parsed app data files; `memo`, the model
    cache, keeps results that cost much and depend only on their input (views/centrality.py)."""
    def vectors(texts):
        return unit(np.asarray(encode(texts), dtype=float)) if texts else np.zeros((0, 1))

    archive = Archive(data)
    labels = {a.key: a.label for a in config.areas.areas}
    views = {"centuries.json": attempt(lambda: centuries(archive, config.centuries)),
             "genealogy.json": attempt(lambda: genealogy(archive, config.genealogy))}
    # Concepts in time and the atlas use the areas the fingerprints give the concepts, and the atlas
    # uses the periods concepts in time places passages in; a view whose input is missing says so.
    found = attempt(lambda: fingerprints(archive, config.areas, vectors))
    views["fingerprints.json"], concept = (found[0], found[1]) if isinstance(found, tuple) else (found, None)
    if concept is None:
        views["concepts-in-time.json"] = views["atlas.json"] = needs("fingerprints.json", views)
    else:
        found = attempt(lambda: concepts_in_time(archive, config.history, vectors, concept["area"]))
        views["concepts-in-time.json"], dated = (found[0], found[1]) if isinstance(found, tuple) else (found, None)
        if dated is None:
            views["atlas.json"] = needs("concepts-in-time.json", views)
        else:
            views["concepts-in-time.json"]["area_labels"] = labels

            def terrain():
                passage_vectors = dict(zip((p["id"] for p in archive.passages),
                                           vectors([p["text"] for p in archive.passages]), strict=True))
                result = atlas(archive, config.atlas, concept["area"], labels, concept["names"], passage_vectors,
                               dated["placed"], dated["schools"], memo)
                # The views name each other's categories: the atlas filters by period.
                result["periods"] = [p["label"] for p in views["concepts-in-time.json"]["periods"]]
                return result
            views["atlas.json"] = attempt(terrain)
    views["table.json"] = attempt(lambda: table(archive, config.table))
    # Every view says what it counts and whom it covers in the same fields (views/common.py).
    return {name: {**views[name], "contract": contract(name, archive, config.areas.subject)} for name in FILES}


def attempt(compute):
    """A view's result, or the record of why the archive does not allow it (common.Unavailable)."""
    try:
        return compute()
    except Unavailable as missing:
        return missing.record()


def needs(name: str, views: dict) -> dict:
    """The record of a view that cannot be made because the view it builds on is not available."""
    return {"unavailable": {"reason": f"needs {name}, which is not available: "
                                      f"{views[name]['unavailable']['reason']}", "needs": {"view": name}}}
