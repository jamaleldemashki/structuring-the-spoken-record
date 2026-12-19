"""JSON data for the exploration web app, made from the knowledge graph (graph.py).

This only decides how the graph is shown: episode codes and titles, which relations (the
NLI-supported ones) and which co-occurrence pairs become edges, and the image links. It
makes no identity, relation or similarity decisions of its own. The edge kinds stay
separate so the app can show what each kind of connection does and doesn't mean.
"""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from spoken_record.adapters.base import stable_id
from spoken_record.contextual import CLASSES, qualify, summarize
from spoken_record.identity_review import REASONS
from spoken_record.web_models import SiteConfig, WebExportConfig

DATA_FILES = ("site.json", "episodes.json", "passages.json", "entities.json", "edges.json", "related.json", "summary.json")
SCHEMA_VERSION = 2


def encode(value) -> bytes:
    """JSON written the same way every time, so validation can compare a rebuild byte for byte."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


# Cloudflare Pages serves files up to 25 MiB; a larger data file is split well below that.
MAX_FILE_BYTES = 20 * 1024 * 1024
SPLIT_KEY = "split_parts"


def split_large(files: dict[str, bytes], limit: int = MAX_FILE_BYTES) -> dict[str, bytes]:
    """Every data file that is a list and larger than ``limit`` becomes parts of whole items, in
    order ("edges.part-1.json", ...), each at most ``limit``; the file itself then names its parts
    ({"split_parts": [...]}) and the app joins them. A larger file that is not a list stops the
    build, so no file is ever too large to serve."""
    out = {}
    for name, data in files.items():
        if len(data) <= limit:
            out[name] = data
            continue
        value = json.loads(data)
        if not isinstance(value, list):
            raise ValueError(f"{name} is {len(data)} bytes, over {limit}, and is not a list that can be split")
        stem = name.removesuffix(".json")
        parts, current, size = [], [], 3  # brackets and the newline
        for item in value:
            item_size = len(encode(item))  # its JSON, with a comma in place of the newline
            if current and size + item_size > limit:
                parts.append(current)
                current, size = [], 3
            current.append(item)
            size += item_size
        parts.append(current)
        names = [f"{stem}.part-{i}.json" for i in range(1, len(parts) + 1)]
        for part_name, part in zip(names, parts):
            out[part_name] = encode(part)
        out[name] = encode({SPLIT_KEY: names})
    return out


def read_joined(folder: Path, name: str) -> bytes:
    """A data file as it was before split_large: its parts joined again when it names them."""
    data = (folder / name).read_bytes()
    value = json.loads(data)
    if not (isinstance(value, dict) and set(value) == {SPLIT_KEY}):
        return data
    joined = [item for part in value[SPLIT_KEY] for item in json.loads((folder / part).read_bytes())]
    return encode(joined)


def facet(episode: dict, name: str | None) -> str | None:
    return episode["facets"].get(name) if name else None


def episode_code(episode: dict, site: SiteConfig) -> str:
    """Short code like "HoP 243" from the series facet and the episode number in the title."""
    number = re.match(site.episode_number_pattern, episode["title"]) if site.episode_number_pattern else None
    series = facet(episode, site.series_facet) or ""
    return f"{series} {number.group(1)}".strip() if number else (series or episode["source_key"])


def episode_title(episode: dict, site: SiteConfig) -> str:
    if site.episode_number_pattern and (number := re.match(site.episode_number_pattern, episode["title"])):
        return episode["title"][number.end():].strip() or episode["title"]
    return episode["title"]


def site_row(site: SiteConfig, present_types: set[str]) -> dict:
    """The site description the app is built from.

    Types that appear in the data but not in the config are added at the end, hidden by
    default, so nothing becomes unreachable.
    """
    types = [t.model_dump() for t in site.entity_types]
    listed = {t["type"] for t in types}
    types += [{"type": t, "label": t, "plural": t, "visible_by_default": False}
              for t in sorted(present_types - listed)]
    return {"schema_version": SCHEMA_VERSION, "archive_id": site.archive_id, "title": site.title,
        "subtitle": site.subtitle, "series_label": site.series_label if site.series_facet else None,
        "era_label": site.era_label if site.era_facet else None, "entity_types": types,
        "lifespan_type": site.lifespan_type, "lived_presets": [p.model_dump() for p in site.lived_presets],
        "search_placeholder": site.search_placeholder, "co_discussed_level": site.co_discussed_level,
        "co_discussed_item_level": site.co_discussed_item_level}


def relation_edges(relations: list[dict], config: WebExportConfig, shown: set[str] | None = None,
                   examples: set[str] | None = None) -> list[dict]:
    """The relations the NLI check supported, as directed and named edges. The evidence is
    the supported pieces outside boilerplate. ``shown`` limits the edges to entities that
    get edges at all. An entity used as a named example (``examples``, roles.py) gets no named
    relations: "Bernard criticized Hiawatha" is about an argument that uses the example."""
    edges = []
    examples = examples or set()
    for r in relations:
        pieces = [e for e in r["evidence"] if e["nli"] == "supported" and not e.get("boilerplate")]
        if r["decision"] != "supported" or not pieces or r["predicate"] in config.hidden_predicates \
                or (shown is not None and not {r["source"], r["target"]} <= shown) \
                or {r["source"], r["target"]} & examples:
            continue
        edges.append({"id": stable_id("we", r["source"], r["predicate"], r["target"]),
            "kind": "relation", "source": r["source"], "target": r["target"], "predicate": r["predicate"],
            "label": config.predicate_labels.get(r["predicate"], r["predicate"].replace("_", " ")),
            "inverse_label": config.inverse_labels.get(
                r["predicate"], f'{config.predicate_labels.get(r["predicate"], r["predicate"].replace("_", " "))} (by)'),
            **({"group": config.predicate_groups[r["predicate"]]} if r["predicate"] in config.predicate_groups else {}),
            "status": "nli_supported", "confidence": round(max(e["score"] for e in pieces), 4),
            "evidence": list(dict.fromkeys(e["passage_id"] for e in sorted(pieces, key=piece_order))),
            "support": support(r, pieces)})
    return edges


def named_ends(piece: dict) -> bool:
    """Both ends of a piece are names in the text, not a pronoun read as one."""
    return piece["subject_kind"] == "mention" and piece["object_kind"] == "mention"


def piece_order(piece: dict):
    """The strongest evidence first: both ends named, then the check model's entailment, then a
    weaker reverse reading, then the proposing model's score, then the passage."""
    return (not named_ends(piece), -piece.get("entailment", 0), piece.get("reverse_entailment", 0), -piece["score"],
            piece["passage_id"])


def support(relation: dict, pieces: list[dict]) -> dict:
    """What a relation rests on, each part on its own, for a reader to weigh: how many passages and
    episodes support it, in how many of those passages both ends are named (not only a pronoun),
    how many pieces of the same claim the check model read as contradicted, and the highest scores
    of the two models. The scores are model outputs, not probabilities, and are not combined."""
    outside = [e for e in relation["evidence"] if not e.get("boilerplate")]
    named = {e["passage_id"] for e in pieces if named_ends(e)}
    return {"passages": len({e["passage_id"] for e in pieces}), "episodes": len({e["episode_id"] for e in pieces}),
            "named_passages": len(named),
            "contradicted": len({e["passage_id"] for e in outside if e["nli"] == "contradicted"}),
            "entailment": max((e["entailment"] for e in pieces if "entailment" in e), default=None),
            "reverse_entailment": max((e["reverse_entailment"] for e in pieces if "reverse_entailment" in e), default=None),
            "proposal": round(max(e["score"] for e in pieces), 4)}


def co_discussed_edges(pairs: list[dict], types: dict[str, str], config: WebExportConfig,
                       shown: set[str] | None = None) -> list[dict]:
    """"Discussed together" edges between the configured types, from a minimum number of
    shared passages on, with their score, episodes and sentence gaps (graph.co_occurrence). All of
    them are exported, the weak ones too (contextual.py): which ones are drawn depends on the
    filters, the evidence inside them and the detail level, so the app picks them
    (web/src/lib/strength.ts)."""
    wanted = set(config.co_discussed_types)
    extra = ("episodes", "score", "gaps")
    return [{"id": row["id"], "kind": "co_discussed", "source": row["source"], "target": row["target"],
             "count": row["count"], "pmi": row["pmi"], **{k: row[k] for k in extra if k in row}, "evidence": row["evidence"]}
            for row in pairs if types[row["source"]] in wanted and types[row["target"]] in wanted
            and row["count"] >= config.min_shared_passages
            and (shown is None or {row["source"], row["target"]} <= shown)]


def contextual_counts(edges: list[dict], episode_of: dict[str, str], config: WebExportConfig) -> dict:
    """How many "discussed together" edges have each kind of evidence across the whole archive
    (contextual.py), and how many of them normal exploration may draw. The app counts again inside
    its filters."""
    classes = Counter(qualify(summarize(e["evidence"], e.get("gaps"), episode_of), config.contextual)
                      for e in edges if e["kind"] == "co_discussed")
    return {"co_discussed_classes": {name: classes.get(name, 0) for name in CLASSES},
            "co_discussed_eligible": sum(n for name, n in classes.items() if name != "weak")}


def only_in_boilerplate(node: dict) -> bool:
    return not node["mentions"] and node.get("boilerplate_mentions", 0) > 0


def entity_row(node: dict, episode_of: dict[str, str], review: dict | None = None) -> dict:
    """The entity as the app shows it. Its episodes and mention count only come from mentions
    outside boilerplate, so the host is not "in every episode" because of the intro. An identity
    marked for review (identity_review.py) says why, and whether the views leave it out."""
    row = {"id": node["id"], "label": node["label"], "type": node["type"], "aliases": node["aliases"],
           "qid": node["qid"], "link_status": node["link_status"], "mention_count": len(node["mentions"]),
           "episode_ids": sorted({episode_of[m["passage_id"]] for m in node["mentions"]}),
           "resolution_status": node["resolution_status"], "occurrences": node["mentions"]}
    if node.get("generic"):
        row["generic"] = True
    if review is not None:
        # In the fixed order of the review, whatever order a stored record has its keys in.
        row["review"] = {"reasons": [k for k in REASONS if k in review["reasons"]], "priority": review["priority"],
                         "exclude_from_views": review["exclude_from_views"]}
    role = node.get("role")
    if role:
        # The name stands for an example ("a giraffe such as Hiawatha"): its Wikidata link, life
        # and image belong to someone else, so they are not shown.
        row["role"] = {"kind": role["role"], "noun": role["noun"], "evidence": role["evidence"]}
        row["qid"], row["link_status"] = None, "withheld"
    facts = node.get("facts") if not role else None
    if facts:
        if facts["life"] is not None:
            row["life"] = facts["life"]
        if facts["image"] and commons_image(facts["image"]):
            row["image"] = commons_image(facts["image"])
    return row


# Browsers can show these directly. Commons renders SVG thumbnails as PNG.
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}
THUMB_WIDTH = 250  # one of the thumbnail widths Wikimedia keeps ready


def commons_image(name: str) -> dict | None:
    """Links for a Commons file: a thumbnail, the original and the file page (author, licence).
    Commons stores a file under the first one and two hex digits of the MD5 of its name."""
    name = name.strip().replace(" ", "_")
    suffix = Path(name).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        return None
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    quoted = quote(name, safe="()',!-._~")
    base = "https://upload.wikimedia.org/wikipedia/commons"
    thumb = f"{base}/thumb/{digest[0]}/{digest[:2]}/{quoted}/{THUMB_WIDTH}px-{quoted}" + (".png" if suffix == ".svg" else "")
    return {"file": name.replace("_", " "), "thumb": thumb,
            "original": f"{base}/{digest[0]}/{digest[:2]}/{quoted}",
            "page": f"https://commons.wikimedia.org/wiki/File:{quoted}"}


def build_web_data(graph: dict, config: WebExportConfig, review_rows: list[dict] | None = None) -> dict[str, bytes]:
    """Turn the knowledge graph into the app's data files. ``review_rows`` (identity_review.jsonl)
    mark the identities to review; without them they are found from the graph alone."""
    from spoken_record.identity_review import review
    if review_rows is None:
        review_rows = review(graph, config.identity_review)
    flagged = {r["corpus_entity_id"]: r for r in review_rows}
    site = config.site
    episode_rows = [{"id": e["id"], "code": episode_code(e, site), "title": episode_title(e, site),
        "date": e["publication_date"][:10] if e["publication_date"] else None, "series": facet(e, site.series_facet),
        "era": facet(e, site.era_facet), "audio_url": e["audio_url"], "source_url": e["source_url"],
        "passage_count": e["passage_count"]} for e in graph["episodes"]]
    passage_rows = [{"id": p["id"], "episode_id": p["episode_id"], "index": p["index"], "start_s": p["start_s"],
        "end_s": p["end_s"], "word_count": p["word_count"], **({"text": p["text"], "timing": p.get("timing", [])} if config.include_passage_text else {})}
        for p in graph["passages"]]
    # An entity only heard in boilerplate (the host in the intro) is left out. Generic terms
    # stay searchable but get no edges.
    visible = [n for n in graph["nodes"] if not only_in_boilerplate(n)]
    episode_of = {p["id"]: p["episode_id"] for p in graph["passages"]}
    entity_rows = [entity_row(n, episode_of, flagged.get(n["id"])) for n in visible]
    types = {n["id"]: n["type"] for n in graph["nodes"]}
    shown = {n["id"] for n in visible if not n.get("generic")}
    examples = {n["id"] for n in visible if n.get("role")}
    edges = relation_edges(graph["relations"], config, shown, examples) + \
        co_discussed_edges(graph["co_occurrence"], types, config, shown)
    related = sorted(({"source": r["source"], "target": r["target"], "score": round(r["score"], 4), "rank": r["rank"],
                       "shared_entity_ids": r["shared_entity_ids"]}
                      for r in graph["related"] if r["method"] == config.discovery_method),
                     key=lambda r: (r["source"], r["rank"], r["target"]))
    summary = {"schema_version": SCHEMA_VERSION, "episodes": len(episode_rows), "passages": len(passage_rows),
        "entities": len(entity_rows), "relation_edges": sum(e["kind"] == "relation" for e in edges),
        "co_discussed_edges": sum(e["kind"] == "co_discussed" for e in edges),
        **contextual_counts(edges, episode_of, config), "related_passages": len(related),
        "relation_status": "nli_supported", "discovery_method": config.discovery_method,
        "lifespans": "enriched", "dated_entities": sum("life" in r for r in entity_rows),
        "example_entities": len(examples), "identities_to_review": len(flagged),
        "identities_left_out_of_views": sum(r["exclude_from_views"] for r in review_rows)}
    # The headings for relations, in the order the config first names them.
    groups = list(dict.fromkeys(config.predicate_groups.values()))
    payload = {"site.json": {**site_row(site, {r["type"] for r in entity_rows}), **({"relation_groups": groups} if groups else {}),
                             "contextual": config.contextual.model_dump()},
               "episodes.json": episode_rows,
               "passages.json": passage_rows, "entities.json": entity_rows, "edges.json": edges,
               "related.json": related, "summary.json": summary}
    return {name: encode(payload[name]) for name in DATA_FILES}
