"""Tests for passage discovery: source coverage, ranking and the evidence it keeps."""

import numpy as np
import pytest

from spoken_record.discovery import (check_embeddings, compute_discovery, exact_cosine, normalized,
                                      prepare_inputs, rank_connections, token_ranges)
from spoken_record.discovery_models import DiscoveryConfig
from spoken_record.extraction_models import ExtractedMention
from spoken_record.models import Episode, TranscriptVersion
from spoken_record.passage_models import Passage
from spoken_record.resolution import resolve_records
from spoken_record.resolution_models import ResolutionConfig


def navigation_records():
    """Two episodes that share a person and have local concepts, a school and a work."""
    texts = {"e1": "Thomas Aquinas discusses form, form and Academy in Book.",
             "e2": "Thomas Aquinas discusses form."}
    episodes = [Episode(created_by_run_id="source", episode_id=eid, corpus_id="hop", source_key=f"{eid}.json",
        source_path=f"HoP/{eid}.json", title=f"Episode {eid}", language="en", metadata_status="matched",
        metadata_method="exact") for eid in texts]
    transcripts = [TranscriptVersion(created_by_run_id="source", transcript_version_id=f"t-{eid}", episode_id=eid,
        kind="raw_asr", text=text, source_sha256="a" * 64, adapter="test", adapter_version="1")
        for eid, text in texts.items()]
    passages = [Passage(created_by_run_id="passages", passage_id=f"p-{eid}", episode_id=eid,
        transcript_version_id=f"t-{eid}", index=0, char_start=0, char_end=len(text), text=text,
        word_count=len(text.split()), timing_precision="unavailable", source_segment_ids=[],
        method="sentence_packing", segmentation_fingerprint="s") for eid, text in texts.items()]
    mentions = []
    for eid, text in texts.items():
        for term, kind in (("Thomas Aquinas", "Person"), ("form", "Concept"), ("Academy", "School"), ("Book", "Work")):
            start = 0
            while (position := text.find(term, start)) >= 0:
                mention_id = f"m-{eid}" if kind == "Person" else f"{eid}-{term}-{position}"
                mentions.append(ExtractedMention(created_by_run_id="extract", mention_id=mention_id, episode_id=eid,
                    transcript_version_id=f"t-{eid}", char_start=position, char_end=position + len(term),
                    text=term, type=kind, score=.9, passage_ids=[f"p-{eid}"], source_window_ids=["w"],
                    extraction_fingerprint="x"))
                start = position + len(term)
    config = ResolutionConfig(normalization="unicode-nfc-casefold-whitespace-v1", aliases="aliases.jsonl",
                              cross_episode_exact_types=["Place"])
    episode_entities, entities, assignments, _, queue = resolve_records(
        "resolve", "hop", mentions, passages, [], config, "fingerprint")
    return (episodes, transcripts, passages, mentions, list(episode_entities), list(entities),
            list(assignments), list(queue))


def config(**changes):
    """Same vector size as the real model, but fake vectors and no model loading."""
    return DiscoveryConfig(revision="a"*40, **changes)


class FakeEncoder:
    """Unit vectors and full token spans, so the results are always the same."""

    def __init__(self, root, settings):
        self.settings = settings

    def encode(self, texts):
        """Identical vectors on purpose, to get a tie in the scores."""
        return [{"vector": [1.] + [0.]*767, "token_count": 5, "special_tokens": 2,
                 "chunks": [{"token_start": 0, "token_end": 5, "encoder_tokens": 7}]} for _ in texts]


def example():
    """Two different passages that share a person and have local topic names."""
    records = navigation_records()
    inputs = prepare_inputs(records, [])
    vectors = [{**row, "passage_id": item["passage_id"], "input_sha256": item["input_sha256"]}
               for row, item in zip(FakeEncoder(None, config()).encode([r["input_text"] for r in inputs]), inputs)]
    return records, inputs, vectors


def test_token_partition_and_invalid_vectors():
    """A last, shorter chunk still covers the rest of a long passage."""
    assert token_ranges(770, 382) == [(0, 382), (382, 764), (764, 770)]
    assert token_ranges(382, 382) == [(0, 382)]
    for vector in ([0., 0.], [float("nan"), 1.]):
        with pytest.raises(ValueError):
            normalized(vector)
    _, inputs, vectors = example()
    check_embeddings(inputs, vectors, config())
    vectors[0]["chunks"][0]["token_end"] = 4
    with pytest.raises(ValueError, match="omit tokens"):
        check_embeddings(inputs, vectors, config())


def test_reviewed_exclusions_preserve_offsets_and_remove_affected_mentions():
    """Only reviewed spans are removed, the rest of the text keeps its tail."""
    records = navigation_records()
    p = records[2][0]
    end = len("Thomas Aquinas")
    exclusion = {"transcript_version_id": p.transcript_version_id,
                 "char_start": 0, "char_end": end, "review_status": "reviewed"}
    rows = prepare_inputs(records, [exclusion])
    row = next(r for r in rows if r["passage_id"] == p.passage_id)
    assert row["input_text"] == p.text[end:]
    assert row["source_spans"] == [[end, len(p.text)]]
    assert not any("m-e1" in ids for ids in row["entity_mentions"].values())
    assert records[2][0].text == p.text
    with pytest.raises(ValueError, match="only reviewed"):
        prepare_inputs(records, [{**exclusion, "review_status": "proposed"}])
    empty = prepare_inputs(records, [{**exclusion, "char_end": len(p.text)}])
    assert empty[0]["status"] == "empty_after_exclusions"


def test_rankings_are_cross_episode_and_only_by_meaning():
    """Shared entities are recorded on a link, but they don't make a link."""
    _, inputs, vectors = example()
    links, counts = rank_connections(inputs, vectors, config())
    assert len(links) == 2 and counts["scored_directed_pairs"] == 2
    assert all(r["source_episode_id"] != r["target_episode_id"] for r in links)
    assert all(r["status"] == "suggested" and r["method"] == "mpnet_cosine" for r in links)
    assert len(links[0]["shared_entity_ids"]) == 1  # Person shared; two local Concepts stay distinct.
    inputs[1]["duplicate_key"] = inputs[0]["duplicate_key"]
    assert rank_connections(inputs, vectors, config())[1]["excluded_duplicate_pairs"] == 2
    assert rank_connections(inputs, vectors, config())[0] == []
    inputs[1]["episode_id"] = inputs[0]["episode_id"]
    counts = rank_connections(inputs, vectors, config())[1]
    assert counts["excluded_same_episode_pairs"] == 2 and counts["excluded_duplicate_pairs"] == 0


def test_no_entity_overlap_can_still_have_embedding_suggestions_and_abstention():
    """No shared names is fine, and a weak cosine gives no graph link."""
    _, inputs, vectors = example()
    for row in inputs:
        row["entity_mentions"] = {}
    links = rank_connections(inputs, vectors, config())[0]
    assert len(links) == 2 and all(r["shared_entity_ids"] == [] for r in links)
    vectors[1]["vector"] = [0., 1.] + [0.]*766
    assert rank_connections(inputs, vectors, config())[0] == []


def test_top_k_ties_use_stable_target_ids():
    """Exactly k per source in any input order."""
    _, inputs, vectors = example()
    inputs.append({**inputs[1], "passage_id": "p-third", "episode_id": "e3", "duplicate_key": "third"})
    vectors.append({**vectors[1], "passage_id": "p-third"})
    links, _ = rank_connections(inputs, vectors, config(top_k=1))
    chosen = [r for r in links if r["source_passage_id"] == "p-e1"]
    assert [r["target_passage_id"] for r in chosen] == ["p-e2"]


def naive_ranking(inputs, vectors, config):
    """The old way: every pair scored in Python, sorted, top k kept."""
    ready = [r for r in inputs if r["status"] == "ready"]
    by_id = {r["passage_id"]: r["vector"] for r in vectors}
    result = []
    for source in ready:
        rows = sorted(((exact_cosine(by_id[source["passage_id"]], by_id[t["passage_id"]]), t["passage_id"])
                       for t in ready if t["episode_id"] != source["episode_id"]
                       and t["duplicate_key"] != source["duplicate_key"]), key=lambda r: (-r[0], r[1]))
        result += [(source["passage_id"], target, score, rank) for rank, (score, target) in enumerate(rows, 1)
                   if rank <= config.top_k and score >= config.minimum_cosine]
    return result


def test_block_ranking_matches_every_pair_in_python():
    """Blocks smaller than the input, ties, duplicates and passages of one episode."""
    random = np.random.default_rng(7)
    raw = random.normal(size=(60, 768))
    raw[10] = raw[11] = raw[12]  # exact ties between targets
    raw[20:30] = raw[0] + random.normal(scale=.1, size=(10, 768))  # a cluster above the floor
    inputs, vectors = [], []
    for i, row in enumerate(raw):
        vector = normalized(row.tolist())
        inputs.append({"passage_id": f"p{i:02d}", "episode_id": f"e{i % 7}", "status": "ready",
                       "duplicate_key": "same" if i in (3, 40) else f"k{i}", "entity_mentions": {},
                       "input_sha256": f"h{i}", "excluded_spans": []})
        vectors.append({"passage_id": f"p{i:02d}", "vector": vector, "chunks": [{}]})
    for settings in (config(top_k=3, minimum_cosine=-1.), config(top_k=2), config(top_k=5, minimum_cosine=.3)):
        links, counts = rank_connections(inputs, vectors, settings, block_size=8)
        assert [(r["source_passage_id"], r["target_passage_id"], r["score"], r["rank"]) for r in links] \
            == naive_ranking(inputs, vectors, settings)
    assert counts["scored_directed_pairs"] == sum(
        1 for s in inputs for t in inputs if s["episode_id"] != t["episode_id"] and s["duplicate_key"] != t["duplicate_key"])


def test_a_model_failure_stops_discovery_instead_of_finding_nothing():
    """A model failure must not look like a result with no related passages."""
    def fail(texts):
        raise RuntimeError("model failed")
    with pytest.raises(RuntimeError, match="model failed"):
        compute_discovery(navigation_records(), [], config(), fail)
    _, _, connections, counts = compute_discovery(
        navigation_records(), [], config(), FakeEncoder(None, config()).encode)
    assert counts["mpnet_cosine_connections"] == 2 and len(connections) == 2
