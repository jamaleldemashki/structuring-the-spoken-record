"""Across centuries: people placed by when they lived, joined when the podcast names them together.

Two kinds of link are kept apart. "Together" is statistical: the two are named in the same
passages (count and PMI from the co-occurrence edges). "Said" is a relation the podcast states,
checked against its passage. Neither says that one influenced the other.
"""

from spoken_record.views.common import Archive, rounded
from spoken_record.views_models import CenturiesConfig


def centuries(archive: Archive, config: CenturiesConfig) -> dict:
    people = [e for e in archive.of_type(*config.types) if archive.middle(e["id"]) is not None]
    ids = {e["id"] for e in people}
    together = [{"a": g["source"], "b": g["target"], "n": g["count"], "pmi": rounded(g["pmi"], 2),
                 "evidence": g["evidence"][:config.evidence_per_pair]}
                for g in archive.together
                if g["source"] in ids and g["target"] in ids and g["count"] >= config.min_shared_passages]
    said = [{"a": g["source"], "b": g["target"], "predicate": g["predicate"], "label": g["label"],
             "kind": "against" if g["predicate"] in config.against else "said", "evidence": g["evidence"][:config.evidence_per_pair]}
            for g in archive.relations if g["source"] in ids and g["target"] in ids]
    return {
        "people": [{"id": e["id"], "start": e["life"]["start"], "end": e["life"].get("end"),
                    "approximate": bool(e["life"].get("approximate")), "middle": archive.middle(e["id"])}
                   for e in sorted(people, key=lambda e: (archive.middle(e["id"]), e["id"]))],
        "together": sorted(together, key=lambda t: (-t["n"], t["a"], t["b"])),
        "said": sorted(said, key=lambda s: (s["a"], s["b"], s["predicate"])),
        "undated": sum(1 for e in archive.of_type(*config.types) if archive.middle(e["id"]) is None),
        "settings": {"min_shared_passages": config.min_shared_passages, "against": config.against},
    }
