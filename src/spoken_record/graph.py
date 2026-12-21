"""The knowledge graph of a build: ``graph.json``.

The graph holds the facts of a build with their evidence, and nothing about how the app
shows them:

* episodes with their metadata and facets
* passages: exact character ranges of the transcript, with times and text, and the timing
  of each transcript segment inside the passage (so the app can follow the audio)
* nodes: one per corpus entity, with its names, Wikidata link, lifespan, occupations, image
  and every mention (passage and character range inside it); mentions in boilerplate are
  only counted, and generic terms are marked (see filters.py)
* relations: every relation GLiREL found between two entities, with the NLI decision and
  every piece of evidence, also the ones the NLI check withheld. With the discourse step, each
  relation also carries its checks after the merge (assertion_checks.py: "asserted" or "withheld"
  and why), and each piece its sentence, the exact spans of its two ends and of a pronoun's name,
  its time, the passages its context reaches, what the sentence does with it (discourse.py) and an
  occurrence ID that pieces of the same sentence share
* claims: the bounded claims of the discourse step (claims.py), with the corpus entities of their
  source, other party and parts, and the check of the concept relation a claim gives
* co-occurrence: every pair of entities named in the same passages, with the count and PMI
* related passages: suggestions from both ranking methods
* boilerplate: the sentences that were not used as evidence
* a node used as a named example of something else (roles.py) carries its ``role``

The web export (web_export.py) and later an RDF export read only this file.
"""

import bisect
import itertools
import json
import math
from collections import defaultdict

from spoken_record.adapters.base import stable_id
from spoken_record.filters import inside

GRAPH_VERSION = 1
# How "discussed together" pairs are scored (ARCHITECTURE.md, "Which links are drawn"). Changing the formula changes
# this name, so a graph says which score it carries; it is recomputed from the stored mentions,
# without running recognition, linking or relation extraction again.
COOCCURRENCE_SCORE = "cosine-log1p/1"
# How far apart two names stand in a shared passage, per evidence passage: 0 in one sentence, 1 in
# adjacent sentences, 2 further apart, and null when the passage has no usable sentence boundaries
# (a language without a splitter, a transcript without punctuation): not known is not far apart.
# Version 1 wrote 2 for those passages too; HoP has none, so its gaps are the same in both.
SENTENCE_GAPS = "closest-sentence-gap/2"
FAR = 2


def primary_passage(mention, passages_by_id: dict) -> str:
    """The passage that contains the first character of the mention."""
    for pid in mention.passage_ids:
        p = passages_by_id[pid]
        if p.char_start <= mention.char_start < p.char_end:
            return pid
    raise ValueError(f"mention {mention.mention_id} starts outside its recorded passages")


def occurrences(passages, mentions, assignments, boilerplate=None, skipped=None) -> dict[str, list[dict]]:
    """All mentions of each entity, as ranges inside their passage (cut at its end). Mentions
    in boilerplate are left out and counted in ``skipped``."""
    by_id = {p.passage_id: p for p in passages}
    entity_of = {a.mention_id: a.corpus_entity_id for a in assignments}
    result = defaultdict(list)
    for m in mentions:
        if boilerplate and inside(boilerplate.get(m.transcript_version_id, []), m.char_start, m.char_end):
            skipped[entity_of[m.mention_id]] += 1
            continue
        pid = primary_passage(m, by_id)
        p = by_id[pid]
        result[entity_of[m.mention_id]].append(
            {"passage_id": pid, "start": m.char_start - p.char_start, "end": min(m.char_end, p.char_end) - p.char_start})
    for rows in result.values():
        rows.sort(key=lambda r: (r["passage_id"], r["start"], r["end"]))
    return result


def association(shared: int, fu: int, fv: int) -> float:
    """How strongly two entities go together: cosine times ln(1 + shared).

    The cosine shared / sqrt(fu x fv) (Salton) is high when two entities are mostly named together,
    so frequent entities do not top every list; ln(1 + shared) weighs the evidence, so one shared
    passage of two rare entities does not outrank many. Counts are distinct passages. A frequency
    below the shared count (missing or stale) is raised to it, so the cosine stays at most 1.
    It ranks pairs for exploration; it is not evidence of influence or agreement.
    """
    if shared <= 0:
        return 0.0
    return shared / math.sqrt(max(fu, shared) * max(fv, shared)) * math.log1p(shared)


def sentence_of(bounds: list[int], start: int) -> int:
    """The index of the sentence holding ``start``, with ``bounds`` from passages.sentence_boundaries."""
    return max(0, bisect.bisect_right(bounds, start) - 1)


def co_occurrence(found: dict[str, list[dict]], passage_count: int, episode_of: dict[str, str] | None = None,
                  sentences: dict[str, list[int]] | None = None) -> list[dict]:
    """Every pair of entities that share a passage, with the shared passages, the episodes they come
    from, the PMI and the association score. Passages tile the transcripts without overlap, and an
    entity named twice in a passage counts once, so no evidence is counted twice.

    PMI compares how often two entities share a passage with what chance would give. The score is
    what the app orders pairs by (`association`). Both describe co-occurrence, not a relation.

    With ``sentences`` (passage ID to sentence boundaries) each pair also gets ``gaps``, aligned with
    its evidence: how many sentences lie between the closest two mentions of the two in that passage,
    capped at FAR, or None for a passage without sentence boundaries (SENTENCE_GAPS). A passage of
    some three hundred words can name two people in unrelated places; two names in one sentence are
    far more often said of each other.
    """
    passages_of = {cid: {o["passage_id"] for o in rows} for cid, rows in found.items()}
    members = defaultdict(set)
    for cid, pids in passages_of.items():
        for pid in pids:
            members[pid].add(cid)
    shared = defaultdict(set)
    for pid, cids in members.items():
        for a, b in itertools.combinations(sorted(cids), 2):
            shared[(a, b)].add(pid)
    at = {}
    if sentences is not None:
        for cid, rows in found.items():
            for o in rows:
                bounds = sentences.get(o["passage_id"])
                if bounds:
                    at.setdefault((cid, o["passage_id"]), set()).add(sentence_of(bounds, o["start"]))

    def gap(a, b, pid):
        if not sentences.get(pid):
            return None
        left, right = at.get((a, pid)), at.get((b, pid))
        if not left or not right:
            return FAR
        return min(FAR, min(abs(x - y) for x in left for y in right))

    edges = []
    for (a, b), pids in sorted(shared.items()):
        pmi = math.log(len(pids) * passage_count / (len(passages_of[a]) * len(passages_of[b])))
        evidence = sorted(pids)
        row = {"id": stable_id("wc", a, b), "source": a, "target": b, "count": len(pids),
               "pmi": round(pmi, 4), "score": round(association(len(pids), len(passages_of[a]), len(passages_of[b])), 6),
               "evidence": evidence}
        if episode_of is not None:
            row["episodes"] = len({episode_of[pid] for pid in pids})
        if sentences is not None:
            row["gaps"] = [gap(a, b, pid) for pid in evidence]
        edges.append(row)
    return edges


def nli_scores(check) -> dict:
    """The check model's scores of one piece, kept apart: entailment and contradiction of the
    hypothesis, and entailment of the reverse one. They are the model's softmax outputs, not
    calibrated probabilities. A piece that was never checked (no antecedent, too long) has none."""
    if check.scores is None:
        return {}
    row = {"entailment": round(check.scores.entailment, 4), "contradiction": round(check.scores.contradiction, 4)}
    if check.reverse_scores is not None:
        row["reverse_entailment"] = round(check.reverse_scores.entailment, 4)
    return row


def sentence_finder(sentences):
    """The sentence holding a character position of a transcript, or None."""
    by_tv = defaultdict(list)
    for row in sentences:
        by_tv[row.transcript_version_id].append(row)
    for rows in by_tv.values():
        rows.sort(key=lambda row: row.char_start)
    starts = {tv: [row.char_start for row in rows] for tv, rows in by_tv.items()}

    def find(tv, position):
        rows = by_tv.get(tv, [])
        i = bisect.bisect_right(starts.get(tv, []), position) - 1
        return rows[i] if i >= 0 and rows[i].char_start <= position < rows[i].char_end else None
    return find


def piece_details(assertion_id, row, tv, interpretation, find, passages_of, link_of, mention_of) -> dict:
    """Where exactly a piece of evidence is and what its sentence does with it (master plan 4.6)."""
    sentence = find(tv, row.head_char_start)
    out = {"sentence": sentence.sentence_id if sentence else None,
           "focal": [sentence.char_start, sentence.char_end] if sentence else None,
           "subject_span": [row.head_char_start, row.head_char_end], "object_span": [row.tail_char_start, row.tail_char_end],
           "predicate_expression": row.prompt_label,
           "time": [sentence.start_s, sentence.end_s] if sentence and sentence.start_s is not None else None,
           "context_passages": [p.passage_id for p in passages_of[tv]
                                if p.char_start < row.context_char_end and p.char_end > row.context_char_start],
           "occurrence": stable_id("eo", assertion_id, sentence.sentence_id if sentence
                                   else f"{row.passage_id}:{row.context_char_start}:{row.context_char_end}")}
    for side, kind, source_id in (("subject", row.head_endpoint_kind, row.head_mention_id),
                                  ("object", row.tail_endpoint_kind, row.tail_mention_id)):
        link = link_of.get(source_id) if kind == "coreference_reference" else None
        if link is None:
            continue
        anchors = [mention_of[m] for m in link.anchor_mention_ids if m in mention_of
                   and row.context_char_start <= mention_of[m].char_start and mention_of[m].char_end <= link.char_start]
        if anchors:
            anchor = max(anchors, key=lambda m: (m.char_end, m.mention_id))
            out[f"{side}_antecedent"] = {"text": anchor.text, "span": [anchor.char_start, anchor.char_end]}
    reading = interpretation["readings"].get(row.candidate_id)
    if reading is not None:
        out["function"] = reading.function
        if reading.cues:
            out["cues"] = [{"kind": c.kind, "text": c.text, "span": [c.char_start, c.char_end],
                            **({"end": c.endpoint} if c.endpoint else {})} for c in reading.cues]
        if reading.competing is not None:
            out["competing"] = reading.competing.model_dump(mode="json")
    check = interpretation["checks"].get(assertion_id)
    if check is not None:
        reasons = check.piece_reasons.get(row.candidate_id, [])
        out["assertive"] = row.candidate_id in check.assertive_candidate_ids
        if reasons:
            out["reasons"] = reasons
    return out


def relations(candidates, assertions, evidence, decisions, passages, boilerplate, interpretation=None) -> list[dict]:
    """Every relation with its NLI decision. Each piece of evidence keeps its own NLI result and
    scores (nli_scores), and says whether it lies in boilerplate. ``interpretation`` (the discourse
    step's records, see build_graph) adds the checks after the merge and the details of each piece."""
    transcript_of = {p.passage_id: p.transcript_version_id for p in passages}
    if interpretation is not None:
        find = sentence_finder(interpretation["sentences"])
        passages_of = defaultdict(list)
        for p in sorted(passages, key=lambda p: (p.transcript_version_id, p.char_start)):
            passages_of[p.transcript_version_id].append(p)
        link_of = {row.reference_id: row for row in interpretation["links"]}
        mention_of = {row.mention_id: row for row in interpretation["mentions"]}

    def in_boilerplate(row):
        spans = boilerplate.get(transcript_of[row.passage_id], [])
        return inside(spans, row.head_char_start, row.head_char_end) or inside(spans, row.tail_char_start, row.tail_char_end)

    check = {row.candidate_id: row for row in evidence}
    decision_of = {row.assertion_id: row for row in decisions}
    by_triple = defaultdict(list)
    for row in candidates:
        if row.decision == "accepted":
            by_triple[(row.head_corpus_entity_id, row.canonical_predicate, row.tail_corpus_entity_id)].append(row)
    result = []
    for assertion in assertions:
        triple = (assertion.subject_corpus_entity_id, assertion.predicate, assertion.object_corpus_entity_id)
        rows = sorted(by_triple[triple], key=lambda row: row.candidate_id)
        items = [{"candidate_id": row.candidate_id, "episode_id": row.episode_id, "passage_id": row.passage_id,
                  "context_start": row.context_char_start, "context_end": row.context_char_end,
                  "subject_text": row.head_text, "object_text": row.tail_text,
                  "subject_kind": row.head_endpoint_kind, "object_kind": row.tail_endpoint_kind,
                  "score": row.score, "nli": check[row.candidate_id].decision,
                  "nli_reason": check[row.candidate_id].reason, **nli_scores(check[row.candidate_id]),
                  "boilerplate": in_boilerplate(row),
                  **(piece_details(assertion.assertion_id, row, transcript_of[row.passage_id], interpretation, find,
                                   passages_of, link_of, mention_of) if interpretation is not None else {})}
                 for row in rows]
        supported = [item["score"] for item in items if item["nli"] == "supported"]
        decision = decision_of[assertion.assertion_id]
        relation = {"id": assertion.assertion_id, "source": triple[0], "predicate": triple[1],
                    "target": triple[2], "decision": decision.decision, "reason": decision.reason,
                    "confidence": max(item["score"] for item in items),
                    "supported_confidence": max(supported) if supported else None, "evidence": items}
        after = interpretation["checks"].get(assertion.assertion_id) if interpretation is not None else None
        if after is not None:
            relation.update({"status": after.status, "checks": after.reasons, "chronology": after.chronology,
                             "types_fit": after.types_fit, "occurrences": len({i["occurrence"] for i in items})})
        result.append(relation)
    return result


def claim_end(end, corpus_of_mention, corpus_of_reference) -> dict:
    entity = corpus_of_mention.get(end.source_id) if end.kind == "mention" else \
        corpus_of_reference.get(end.source_id) if end.kind == "coreference_reference" else None
    return {"kind": end.kind, "text": end.text, "span": [end.char_start, end.char_end], "entity": entity,
            **({"named_text": end.named_text} if end.named_text and end.named_text != end.text else {})}


def claim_rows(interpretation, types) -> list[dict]:
    """The claims with corpus entities. A concept relation is "asserted" when NLI supported it and
    both ends are still distinct concepts after the merge."""
    corpus_of_mention = {row.mention_id: row.corpus_entity_id for row in interpretation["assignments"]}
    corpus_of_reference = {row.reference_id: row.corpus_entity_id for row in interpretation["links"]
                           if row.corpus_entity_id}
    check_of = {row.claim_id: row for row in interpretation["concept_checks"]}
    out = []
    for claim in sorted(interpretation["claims"], key=lambda c: c.claim_id):
        row = {"id": claim.claim_id, "family": claim.family, "form": claim.form, "episode_id": claim.episode_id,
               "passage_id": claim.passage_id, "sentence_id": claim.sentence_id, "span": [claim.char_start, claim.char_end],
               "source": claim_end(claim.source, corpus_of_mention, corpus_of_reference), "stance": claim.stance,
               "other": claim_end(claim.other, corpus_of_mention, corpus_of_reference) if claim.other else None,
               "reporting": claim.reporting.text if claim.reporting else None,
               "proposition": {"text": claim.proposition.text, "span": [claim.proposition.char_start, claim.proposition.char_end]},
               "slots": {name: {"text": span.text, "span": [span.char_start, span.char_end],
                                "entities": sorted({corpus_of_mention[m] for m in claim.slot_mentions.get(name, [])
                                                    if m in corpus_of_mention})}
                         for name, span in sorted(claim.slots.items())},
               "polarity": claim.polarity, "qualifications": [q.text for q in claim.qualifications],
               "function": claim.function, "concept_relation": None}
        check = check_of.get(claim.claim_id)
        if check is not None:
            subject, obj = corpus_of_mention.get(check.subject_mention_id), corpus_of_mention.get(check.object_mention_id)
            fits = subject is not None and obj is not None and subject != obj \
                and types.get(subject) == "Concept" and types.get(obj) == "Concept"
            status = "not_supported" if check.decision != "supported" else "asserted" if fits else "withheld"
            row["concept_relation"] = {"predicate": check.predicate, "subject": subject, "object": obj,
                                       "decision": check.decision, "reason": check.reason, "status": status,
                                       "hypothesis": check.hypothesis, "entailment": check.entailment,
                                       "contradiction": check.contradiction,
                                       "premise": [check.premise_start, check.premise_end]}
        out.append(row)
    return out


def timing(passage, segment_by_id) -> list[list[float]]:
    """The transcript segments of a passage as ``[from, to, start_s, end_s]``: their character
    range relative to the passage and their times. Whisper only gives times per segment (a few
    seconds of speech), not per word, so this is as fine as the source goes. A segment can
    begin in the previous passage or go on into the next one, then ``from`` is below 0 or
    ``to`` is past the end. Keeping the full range lets the app split the segment's time at
    the passage boundary in the right place."""
    rows = []
    for segment_id in passage.source_segment_ids:
        segment = segment_by_id.get(segment_id)
        if segment is None or segment.start_s is None or segment.end_s is None:
            continue
        rows.append([segment.char_start - passage.char_start, segment.char_end - passage.char_start,
                     round(segment.start_s, 2), round(segment.end_s, 2)])
    return rows


def node(entity, found, facts, skipped, generic, role=None) -> dict:
    row = {"id": entity.corpus_entity_id, "type": entity.type, "label": entity.canonical_label,
           "aliases": sorted(set(entity.observed_surfaces) - {entity.canonical_label}),
           "qid": facts.qid if facts else entity.wikidata_qid, "link_status": entity.link_status,
           "link_confidence": entity.link_confidence, "resolution_method": entity.resolution_method,
           "resolution_status": entity.resolution_status, "mention_count": entity.mention_count,
           "episode_ids": sorted(entity.episode_ids), "mentions": found.get(entity.corpus_entity_id, []),
           "boilerplate_mentions": skipped.get(entity.corpus_entity_id, 0), "generic": entity.corpus_entity_id in generic}
    if role is not None:
        row["role"] = {key: value for key, value in role.items() if key != "corpus_entity_id"}
    if facts is not None:
        row["facts"] = {"qid_source": facts.qid_source, "is_human": facts.is_human,
                        "life": facts.life.model_dump() if facts.life else None,
                        "occupation_qids": facts.occupation_qids, "image": facts.image}
    return row


def build_graph(build_id, corpus_id, episodes, passages, mentions, entities, assignments, relation_candidates,
                assertions, verification_evidence, verification_decisions, facts, connections,
                boilerplate=None, generic=None, segments=None, roles=None, sentence_bounds=None,
                interpretation=None) -> dict:
    """The graph of a build. ``sentence_bounds`` (passage ID to the sentence boundaries inside it,
    sentences.passage_bounds) lets "discussed together" pairs say how close the two names stand
    (co_occurrence); without it, as in builds made before the sentence gaps, they do not.

    ``interpretation`` holds the records of the discourse step and of the checks after the merge:
    ``sentences``, ``readings`` (candidate ID to RelationReading), ``checks`` (assertion ID to
    AssertionCheck), ``claims``, ``concept_checks``, the lifted pronoun ``links``, the ``mentions``
    and the ``assignments``, and ``provenance`` (the models and settings). Builds made before it
    have none, and their graph is the same as before."""
    boilerplate, generic = boilerplate or {}, generic or set()
    role_of = {row["corpus_entity_id"]: row for row in roles or []}
    segment_by_id = {segment.segment_id: segment for segment in segments or []}
    skipped = defaultdict(int)
    found = occurrences(passages, mentions, assignments, boilerplate, skipped)
    count = defaultdict(int)
    for p in passages:
        count[p.episode_id] += 1
    facts_of = {row.corpus_entity_id: row for row in facts}
    episode_rows = [{"id": e.episode_id, "title": e.title, "source_key": e.source_key,
                     "publication_date": e.publication_date, "audio_url": e.audio_url, "source_url": e.source_url,
                     "facets": e.facets, "passage_count": count[e.episode_id]}
                    for e in sorted(episodes, key=lambda e: e.episode_id)]
    passage_rows = [{"id": p.passage_id, "episode_id": p.episode_id, "index": p.index, "char_start": p.char_start,
                     "char_end": p.char_end, "start_s": p.start_s, "end_s": p.end_s, "word_count": p.word_count,
                     "text": p.text, "timing": timing(p, segment_by_id)} for p in sorted(passages, key=lambda p: (p.episode_id, p.index))]
    nodes = [node(e, found, facts_of.get(e.corpus_entity_id), skipped, generic, role_of.get(e.corpus_entity_id))
             for e in sorted(entities, key=lambda e: e.corpus_entity_id)]
    episode_of = {p.transcript_version_id: p.episode_id for p in passages}
    related = sorted(({"source": c["source_passage_id"], "target": c["target_passage_id"], "method": c["method"],
                       "score": c["score"], "rank": c["rank"], "shared_entity_ids": sorted(c["shared_entity_ids"])}
                      for c in connections if c["decision"] == "selected"),
                     key=lambda r: (r["method"], r["source"], r["rank"], r["target"]))
    graph = {"graph_version": GRAPH_VERSION, "build_id": build_id, "corpus_id": corpus_id,
             "episodes": episode_rows, "passages": passage_rows, "nodes": nodes,
             "relations": relations(relation_candidates, assertions, verification_evidence, verification_decisions,
                                    passages, boilerplate, interpretation),
             "co_occurrence": co_occurrence(found, len(passages), {p.passage_id: p.episode_id for p in passages},
                                            sentence_bounds),
             "co_occurrence_score": COOCCURRENCE_SCORE,
             **({"co_occurrence_gaps": SENTENCE_GAPS} if sentence_bounds is not None else {}), "related": related,
             "boilerplate": [{"episode_id": episode_of[tv], "char_start": start, "char_end": end}
                             for tv, spans in sorted(boilerplate.items()) for start, end in spans]}
    if interpretation is not None:
        graph["claims"] = claim_rows(interpretation, {e.corpus_entity_id: e.type for e in entities})
        graph["provenance"] = interpretation["provenance"]
    graph["counts"] = {"episodes": len(episode_rows), "passages": len(passage_rows), "nodes": len(nodes),
                       "relations": len(graph["relations"]),
                       "nli_supported_relations": sum(r["decision"] == "supported" for r in graph["relations"]),
                       "co_occurrence_pairs": len(graph["co_occurrence"]), "related_passages": len(related),
                       "generic_nodes": sum(n["generic"] for n in nodes),
                       "example_nodes": sum("role" in n for n in nodes),
                       "boilerplate_sentences": len(graph["boilerplate"]),
                       "boilerplate_mentions": sum(skipped.values())}
    if interpretation is not None:
        graph["counts"].update({
            "asserted_relations": sum(r.get("status") == "asserted" for r in graph["relations"]),
            "withheld_relations": sum(r.get("status") == "withheld" for r in graph["relations"]),
            "claims": len(graph["claims"]),
            "asserted_concept_relations": sum((c["concept_relation"] or {}).get("status") == "asserted"
                                              for c in graph["claims"])})
    return graph


def encode(graph: dict) -> bytes:
    """Written the same way every time, so a rebuild can be compared byte for byte."""
    return (json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
