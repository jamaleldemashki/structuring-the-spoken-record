"""JSON data for the exploration web app, made from the knowledge graph (graph.py).

This only decides how the graph is shown: episode codes and titles, which relations (the
NLI-supported ones) and which co-occurrence pairs become edges, and the image links. It
makes no identity, relation or similarity decisions of its own. The edge kinds stay
separate so the app can show what each kind of connection does and doesn't mean.
"""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

from spoken_record.adapters.base import stable_id
from spoken_record.contextual import CLASSES, qualify, summarize
from spoken_record.identity_review import REASONS
from spoken_record.web_models import SiteConfig, WebExportConfig

DATA_FILES = ("site.json", "episodes.json", "passages.json", "entities.json", "edges.json", "related.json", "summary.json")
SCHEMA_VERSION = 2


def encode(value) -> bytes:
    """JSON written the same way every time, so validation can compare a rebuild byte for byte. Strict
    JSON: a NaN or an infinity is an error here, not a "NaN" a browser cannot parse."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("utf-8")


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
        "co_discussed_item_level": site.co_discussed_item_level,
        # Only when given, so an archive that names no view keeps its site.json as before.
        **({"view_labels": dict(sorted(site.view_labels.items()))} if site.view_labels else {})}


def clip(span, passage) -> list[int] | None:
    """A transcript range as a range inside the passage text, cut at its ends."""
    if span is None:
        return None
    start, end = max(span[0], passage["char_start"]), min(span[1], passage["char_end"])
    return [start - passage["char_start"], end - passage["char_start"]] if start < end else None


def quotes(pieces: list[dict], passages: dict) -> list[dict]:
    """Where exactly each passage says it (master plan 4.6): the sentence, the two ends and a
    pronoun's name, as ranges inside the passage text. One per sentence, strongest first."""
    out, seen = [], set()
    for e in sorted(pieces, key=piece_order):
        if e.get("occurrence") in seen:
            continue
        seen.add(e.get("occurrence"))
        p = passages[e["passage_id"]]
        ends = [clip(e.get("subject_span"), p), clip(e.get("object_span"), p),
                *(clip(e[f"{side}_antecedent"]["span"], p) for side in ("subject", "object") if f"{side}_antecedent" in e)]
        out.append({"passage_id": e["passage_id"], "sentence": clip(e.get("focal"), p),
                    "ends": [span for span in ends if span], **({"time": e["time"]} if e.get("time") else {})})
    return out


def relation_edges(relations: list[dict], config: WebExportConfig, shown: set[str] | None = None,
                   examples: set[str] | None = None, passages: dict | None = None) -> list[dict]:
    """The relations the NLI check supported, as directed and named edges. The evidence is
    the supported pieces outside boilerplate. ``shown`` limits the edges to entities that
    get edges at all. An entity used as a named example (``examples``, roles.py) gets no named
    relations: "Bernard criticized Hiawatha" is about an argument that uses the example.

    A relation the checks after the merge withheld (assertion_checks.py: "status") is not an
    edge, and the evidence of one they kept is only the pieces that state it; each edge then says
    where in each passage (``quotes``, given ``passages``)."""
    edges = []
    examples = examples or set()
    for r in relations:
        checked = "status" in r
        pieces = [e for e in r["evidence"] if e["nli"] == "supported" and not e.get("boilerplate")
                  and (not checked or e.get("assertive"))]
        if r["decision"] != "supported" or not pieces or r["predicate"] in config.hidden_predicates \
                or (shown is not None and not {r["source"], r["target"]} <= shown) \
                or {r["source"], r["target"]} & examples or (checked and r["status"] != "asserted"):
            continue
        edges.append({"id": stable_id("we", r["source"], r["predicate"], r["target"]),
            "kind": "relation", "source": r["source"], "target": r["target"], "predicate": r["predicate"],
            "label": config.predicate_labels.get(r["predicate"], r["predicate"].replace("_", " ")),
            "inverse_label": config.inverse_labels.get(
                r["predicate"], f'{config.predicate_labels.get(r["predicate"], r["predicate"].replace("_", " "))} (by)'),
            **({"group": config.predicate_groups[r["predicate"]]} if r["predicate"] in config.predicate_groups else {}),
            "status": "nli_supported", "confidence": round(max(e["score"] for e in pieces), 4),
            "evidence": list(dict.fromkeys(e["passage_id"] for e in sorted(pieces, key=piece_order))),
            "support": support(r, pieces),
            **({"quotes": quotes(pieces, passages)} if checked and passages is not None else {})})
    return edges


def claim_edges(claims: list[dict], config: WebExportConfig, shown: set[str], passages: dict) -> list[dict]:
    """The experimental relations between two ideas that attributed claims give (claims.py): one
    edge per pair and predicate, saying whose claims they are. The views leave them out."""
    groups = defaultdict(list)
    for c in claims:
        rel = c["concept_relation"]
        if rel and rel["status"] == "asserted" and {rel["subject"], rel["object"]} <= shown:
            groups[(rel["subject"], rel["predicate"], rel["object"])].append(c)
    edges = []
    for (subject, predicate, obj), rows in sorted(groups.items()):
        rows.sort(key=lambda c: (-c["concept_relation"]["entailment"], c["passage_id"], c["id"]))
        label = config.predicate_labels.get(predicate, predicate.replace("_", " "))
        edges.append({"id": stable_id("we", subject, predicate, obj), "kind": "relation", "source": subject,
                      "target": obj, "predicate": predicate, "label": label,
                      "inverse_label": config.inverse_labels.get(predicate, f"{label} (by)"),
                      **({"group": config.predicate_groups[predicate]} if predicate in config.predicate_groups else {}),
                      "status": "nli_supported", "experimental": True,
                      "attributed_to": sorted({c["source"]["entity"] for c in rows if c["source"]["entity"]}),
                      "narrator": any(c["source"]["kind"] == "narrator" for c in rows),
                      "confidence": max(c["concept_relation"]["entailment"] for c in rows),
                      "evidence": list(dict.fromkeys(c["passage_id"] for c in rows)),
                      "support": {"passages": len({c["passage_id"] for c in rows}),
                                  "episodes": len({c["episode_id"] for c in rows}), "named_passages": 0,
                                  "contradicted": 0, "entailment": max(c["concept_relation"]["entailment"] for c in rows),
                                  "reverse_entailment": None, "proposal": None},
                      "quotes": [{"passage_id": c["passage_id"], "sentence": clip(c["span"], passages[c["passage_id"]]),
                                  "ends": [span for span in (clip(c["slots"][k]["span"], passages[c["passage_id"]])
                                                             for k in sorted(c["slots"])) if span]} for c in rows]})
    return edges


def claim_rows(claims: list[dict], shown_entities: set[str], passages: dict, non_assertive: set[str]) -> list[dict]:
    """The claims the entity panel lists: those with a known source (or the narrator) in a
    sentence that states them, as ranges inside their passage."""
    out = []
    for c in claims:
        source = c["source"]["entity"]
        if c["function"] in non_assertive or (source is None and c["source"]["kind"] != "narrator") \
                or (source is not None and source not in shown_entities):
            continue
        p = passages[c["passage_id"]]
        other = c["other"]["entity"] if c["other"] and c["other"]["entity"] in shown_entities else None
        out.append({"id": c["id"], "family": c["family"], "form": c["form"], "source": source,
                    "narrator": c["source"]["kind"] == "narrator", "stance": c["stance"], "other": other,
                    "passage_id": c["passage_id"], "sentence": clip(c["span"], p),
                    "proposition": c["proposition"]["text"], "proposition_span": clip(c["proposition"]["span"], p),
                    "slots": {k: {"text": v["text"], "span": clip(v["span"], p),
                                  "entities": [x for x in v["entities"] if x in shown_entities]}
                              for k, v in c["slots"].items()},
                    "polarity": c["polarity"], "qualifications": c["qualifications"],
                    "concept_relation": c["concept_relation"]["predicate"]
                    if c["concept_relation"] and c["concept_relation"]["status"] == "asserted" else None})
    return out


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
    passage_by_id = {p["id"]: p for p in graph["passages"]}
    edges = relation_edges(graph["relations"], config, shown, examples, passage_by_id) + \
        claim_edges(graph.get("claims", []), config, shown, passage_by_id) + \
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
        "identities_left_out_of_views": sum(r["exclude_from_views"] for r in review_rows),
        **({"withheld_relations": graph["counts"]["withheld_relations"],
            "experimental_edges": sum(bool(e.get("experimental")) for e in edges)} if "claims" in graph else {})}
    # The headings for relations, in the order the config first names them.
    groups = list(dict.fromkeys(config.predicate_groups.values()))
    payload = {"site.json": {**site_row(site, {r["type"] for r in entity_rows}), **({"relation_groups": groups} if groups else {}),
                             "contextual": config.contextual.model_dump()},
               "episodes.json": episode_rows,
               "passages.json": passage_rows, "entities.json": entity_rows, "edges.json": edges,
               "related.json": related, "summary.json": summary}
    files = {name: encode(payload[name]) for name in DATA_FILES}
    if "claims" in graph:
        # Builds with the discourse step only, so the app data of older builds stays the same.
        files["claims.json"] = encode(claim_rows(graph["claims"], {r["id"] for r in entity_rows}, passage_by_id,
                                                 set(graph["provenance"]["non_assertive"])))
    return files
