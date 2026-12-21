"""A build as RDF: six layers of instance data in N-Triples and the archive's vocabulary in Turtle.

| Layer | What it holds |
|---|---|
| source | podcast, episodes, transcript versions, source segments, speakers, speaker turns, passages, sentences, boilerplate spans |
| entities | entities with labels, types and identity status; merged entity ids; mentions |
| links | Wikidata link decisions with their candidates; facts taken from Wikidata |
| assertions | every relation assertion (supported, contradicted, abstained) with its evidence spans and verification results |
| associations | raw co-occurrence, qualified "discussed together" associations, passage similarity |
| provenance | the build, one activity per step with its settings hash, the models and the pipeline |

Every statement is an assertion resource (ADR-0026, ADR-0028): no triple between two entities
says that something is true. The layers are files of their own, so a reader loads what it needs;
together they are one graph. Resources are written in the order of their record ids, so the same
build gives the same bytes.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from spoken_record.adapters.base import stable_id
from spoken_record.semantic.source import BuildSource, episode_records
from spoken_record.semantic.terms import (WIKIDATA, TripleFile, any_uri, datetime, decimal, iri, literal, name,
                                          typed)

LAYERS = ("source", "entities", "links", "assertions", "associations", "provenance")
CATEGORY_CLASS = {"claim": "sr:AttributedClaim", "historical": "sr:HistoricalRelationship",
                  "bibliographical": "sr:BibliographicalRelationship", "agreement": "sr:Agreement",
                  "disagreement": "sr:Disagreement", "comparison": "sr:RhetoricalComparison",
                  "conceptual": "sr:ConceptRelation"}
ENDPOINT = {"mention": "sr:named", "coreference_reference": "sr:pronoun"}
# What each step does, for the provenance layer. "graph" has no settings of its own.
STEPS = {"segment": "passages and sentences", "extract": "mention detection", "resolve": "identity resolution",
         "refine": "identity refinement", "refine_episode": "identity refinement inside episodes",
         "link": "Wikidata linking", "coreference": "pronoun resolution", "relations": "relation proposals",
         "verify": "NLI verification", "discover": "related passages", "enrich": "Wikidata facts",
         "web": "app data and contextual qualification", "filters": "boilerplate and generic terms",
         "search": "question search", "views": "analytical views", "predicates": "predicate registry",
         "discourse": "discourse functions and bounded claims",
         "graph": "co-occurrence and the knowledge graph"}
DATETIME = re.compile(r"^-?\d{4,}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)?$")
DATE = re.compile(r"^-?\d{4,}-\d\d-\d\d$")

T = name("rdf:type")
ID = name("sr:identifier")


class Names:
    """IRIs of the archive: {base}{kind}/{record id}."""

    def __init__(self, base: str, build_id: str):
        self.base, self.build_id = base, build_id

    def res(self, kind: str, ident: str) -> str:
        return iri(f"{self.base}{kind}/{ident}")

    def vocab(self, term: str) -> str:
        return iri(f"{self.base}vocabulary/{term}")

    def activity(self, step: str) -> str:
        return iri(f"{self.base}activity/{self.build_id}/{step}")

    def podcast(self, corpus_id: str) -> str:
        return self.res("podcast", corpus_id)


def wikidata(qid: str) -> str:
    return iri(WIKIDATA + qid)


def date_literal(value: str) -> str | None:
    if DATETIME.match(value):
        return datetime(value)
    if DATE.match(value):
        return typed(value, "date")
    return None


def models_in(settings: dict) -> list[tuple[str, str]]:
    """The pinned models a settings file names (repo_id with revision, at any depth)."""
    found = []

    def walk(value):
        if isinstance(value, dict):
            for prefix in ("", "encoder_"):
                if isinstance(value.get(f"{prefix}repo_id"), str) and isinstance(value.get(f"{prefix}revision"), str):
                    found.append((value[f"{prefix}repo_id"], value[f"{prefix}revision"]))
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(settings)
    return sorted(set(found))


class Writer:
    """Writes the layers of one build. `counts` holds the resources written per kind."""

    def __init__(self, source: BuildSource, base: str, include_text: bool, out: Path):
        from spoken_record.web_export import episode_code, only_in_boilerplate

        self.s, self.n, self.include_text, self.out = source, Names(base, source.manifest["build_id"]), include_text, out
        self.counts: dict[str, int] = defaultdict(int)
        graph = source.graph
        self.episode_of = {p["id"]: p["episode_id"] for p in graph["passages"]}
        self.passage = {p["id"]: p for p in graph["passages"]}
        self.nodes = {n["id"]: n for n in graph["nodes"]}
        self.codes = {e["id"]: episode_code(e, source.web.site) for e in graph["episodes"]}
        visible = [n for n in graph["nodes"] if not only_in_boilerplate(n)]
        self.shown = {n["id"] for n in visible if not n.get("generic")}
        self.examples = {n["id"] for n in visible if n.get("role")}
        self.tv_of: dict[str, str] = {}
        self.speakers_in: dict[str, list[tuple[int, int, list[str]]]] = defaultdict(list)

    # -- helpers --------------------------------------------------------------------------------

    def activity(self, step: str) -> str:
        return self.n.activity(step)

    def span(self, f: TripleFile, subject: str, start: int, end: int) -> None:
        f.add(subject, name("oa:start"), literal(start))
        f.add(subject, name("oa:end"), literal(end))

    def seconds(self, f: TripleFile, subject: str, row: dict) -> None:
        if row.get("start_s") is not None:
            f.add(subject, name("sr:startSeconds"), decimal(row["start_s"]))
        if row.get("end_s") is not None:
            f.add(subject, name("sr:endSeconds"), decimal(row["end_s"]))

    def speaker(self, episode_id: str, label: str) -> str:
        return self.n.res("speaker", stable_id("spk", episode_id, label))

    # -- layers ---------------------------------------------------------------------------------

    def write(self) -> dict[str, dict]:
        files = {layer: TripleFile(self.out / f"{layer}.nt.gz") for layer in LAYERS}
        try:
            self.write_podcast(files["source"])
            mention_entity = self.mention_index()
            for folder in sorted(self.s.folders, key=lambda f: json.loads((f / "episode.json").read_bytes())["episode_id"]):
                self.write_episode(files["source"], files["entities"], episode_records(folder), mention_entity)
            self.write_boilerplate(files["source"])
            self.write_entities(files["entities"])
            self.write_links(files["links"])
            self.write_assertions(files["assertions"])
            self.write_claims(files["assertions"])
            self.write_associations(files["associations"])
            self.write_provenance(files["provenance"])
        finally:
            for f in files.values():
                f.close()
        return {layer: {"file": f.path.name, "triples": f.count} for layer, f in files.items()}

    def write_podcast(self, f: TripleFile) -> None:
        corpus_id, site = self.s.corpus.corpus_id, self.s.web.site
        podcast = self.n.podcast(corpus_id)
        f.add(podcast, T, name("sr:Podcast"))
        f.add(podcast, ID, literal(corpus_id))
        f.add(podcast, name("rdfs:label"), literal(site.title))
        f.add(podcast, name("sr:build"), self.n.res("build", self.n.build_id))
        self.counts["podcasts"] += 1

    def mention_index(self) -> dict[tuple[str, int, int], tuple[str, str]]:
        """(episode, transcript start, end) of each mention the graph keeps, with its entity and
        passage. graph.json holds mention offsets inside the passage; the export puts every span
        on the transcript, as the evidence spans already are."""
        index = {}
        for node in self.s.graph["nodes"]:
            for m in node["mentions"]:
                p = self.passage[m["passage_id"]]
                index[(p["episode_id"], p["char_start"] + m["start"], p["char_start"] + m["end"])] = (node["id"], m["passage_id"])
        return index

    def write_episode(self, f: TripleFile, entities: TripleFile, rec: dict, mention_entity: dict) -> None:
        from spoken_record.languages import processing_language

        e, tv = rec["episode.json"], rec["transcript.json"]
        ep_id, tv_id = e["episode_id"], tv["transcript_version_id"]
        ep, tvr = self.n.res("episode", ep_id), self.n.res("transcript", tv_id)
        self.tv_of[ep_id] = tv_id
        f.add(ep, T, name("sr:Episode"))
        f.add(ep, ID, literal(ep_id))
        f.add(ep, name("sr:podcast"), self.n.podcast(self.s.corpus.corpus_id))
        f.add(ep, name("dcterms:title"), literal(e["title"]))
        f.add(ep, name("sr:code"), literal(self.codes[ep_id]))
        if e.get("publication_date") and (value := date_literal(e["publication_date"])):
            f.add(ep, name("schema:datePublished"), value)
        if e.get("audio_url"):
            f.add(ep, name("sr:audio"), any_uri(e["audio_url"]))
        if e.get("source_url"):
            f.add(ep, name("schema:url"), any_uri(e["source_url"]))
        if e.get("source_key"):
            f.add(ep, name("sr:sourceKey"), literal(e["source_key"]))
        if e.get("language"):
            f.add(ep, name("dcterms:language"), literal(e["language"]))
        f.add(ep, name("sr:processingLanguage"), literal(processing_language(e.get("language"))))
        for facet, value in sorted((e.get("facets") or {}).items()):
            if value is not None:
                f.add(ep, self.n.vocab(facet), literal(str(value)))
        f.add(ep, name("sr:transcriptVersion"), tvr)
        self.counts["episodes"] += 1

        f.add(tvr, T, name("sr:TranscriptVersion"))
        f.add(tvr, ID, literal(tv_id))
        f.add(tvr, name("sr:episode"), ep)
        f.add(tvr, name("sr:sha256"), literal(tv["source_sha256"]))
        f.add(tvr, name("sr:length"), literal(len(tv["text"])))
        f.add(tvr, name("sr:method"), literal(f'{tv["adapter"]}/{tv["adapter_version"]}'))
        self.counts["transcript_versions"] += 1

        labels = set()
        for seg in rec["segments.jsonl"]:
            s = self.n.res("segment", seg["segment_id"])
            f.add(s, T, name("sr:SourceSegment"))
            f.add(s, ID, literal(seg["segment_id"]))
            f.add(s, name("sr:transcriptVersion"), tvr)
            self.span(f, s, seg["char_start"], seg["char_end"])
            f.add(s, name("sr:index"), literal(seg["index"]))
            self.seconds(f, s, seg)
            if seg.get("speaker_label"):
                labels.add(seg["speaker_label"])
                f.add(s, name("sr:speaker"), self.speaker(ep_id, seg["speaker_label"]))
            self.counts["source_segments"] += 1

        for p in sorted(rec["passages.jsonl"], key=lambda p: p["index"]):
            pr = self.n.res("passage", p["passage_id"])
            f.add(pr, T, name("sr:Passage"))
            f.add(pr, ID, literal(p["passage_id"]))
            f.add(pr, name("sr:episode"), ep)
            f.add(pr, name("sr:transcriptVersion"), tvr)
            self.span(f, pr, p["char_start"], p["char_end"])
            f.add(pr, name("sr:index"), literal(p["index"]))
            self.seconds(f, pr, p)
            if self.include_text:
                f.add(pr, name("sr:text"), literal(tv["text"][p["char_start"]:p["char_end"]]))
            self.counts["passages"] += 1

        sentence_of = {}
        turns: dict[int, set[str]] = defaultdict(set)
        for sent in rec["sentences.jsonl"] or []:
            sr_ = self.n.res("sentence", sent["sentence_id"])
            f.add(sr_, T, name("sr:Sentence"))
            f.add(sr_, ID, literal(sent["sentence_id"]))
            f.add(sr_, name("sr:passage"), self.n.res("passage", sent["passage_id"]))
            self.span(f, sr_, sent["char_start"], sent["char_end"])
            f.add(sr_, name("sr:index"), literal(sent["index"]))
            self.seconds(f, sr_, sent)
            if sent.get("timing_precision"):
                f.add(sr_, name("sr:timingPrecision"), literal(sent["timing_precision"]))
            # An unknown speaker is null in the index and gets no speaker resource.
            named = [label for label in sent.get("speakers") or [] if label]
            for label in named:
                labels.add(label)
                f.add(sr_, name("sr:speaker"), self.speaker(ep_id, label))
            if named:
                self.speakers_in[sent["passage_id"]].append((sent["char_start"], sent["char_end"], named))
            if sent.get("turn") is not None:
                f.add(sr_, name("sr:speakerTurn"), self.n.res("turn", stable_id("turn", tv_id, str(sent["turn"]))))
                turns[sent["turn"]].update(named)
            for mid in sent.get("mention_ids") or []:
                sentence_of[mid] = sent["sentence_id"]
            self.counts["sentences"] += 1
        for turn, speakers in sorted(turns.items()):
            tr = self.n.res("turn", stable_id("turn", tv_id, str(turn)))
            f.add(tr, T, name("sr:SpeakerTurn"))
            f.add(tr, name("sr:index"), literal(turn))
            f.add(tr, name("sr:episode"), ep)
            for label in sorted(speakers):
                f.add(tr, name("sr:speaker"), self.speaker(ep_id, label))
            self.counts["speaker_turns"] += 1
        for label in sorted(labels):
            sp = self.speaker(ep_id, label)
            f.add(sp, T, name("sr:Speaker"))
            f.add(sp, name("sr:speakerLabel"), literal(label))
            f.add(sp, name("sr:episode"), ep)
            self.counts["speakers"] += 1

        extract = self.activity("extract")
        for m in sorted(rec["mentions.jsonl"], key=lambda m: m["mention_id"]):
            found = mention_entity.get((ep_id, m["char_start"], m["char_end"]))
            if found is None:
                continue
            entity_id, passage_id = found
            mr = self.n.res("mention", m["mention_id"])
            entities.add(mr, T, name("sr:Mention"))
            entities.add(mr, ID, literal(m["mention_id"]))
            entities.add(mr, name("sr:denotes"), self.n.res("entity", entity_id))
            entities.add(mr, name("sr:passage"), self.n.res("passage", passage_id))
            if m["mention_id"] in sentence_of:
                entities.add(mr, name("sr:sentence"), self.n.res("sentence", sentence_of[m["mention_id"]]))
            self.span(entities, mr, m["char_start"], m["char_end"])
            entities.add(mr, name("sr:surface"), literal(m["text"]))
            entities.add(mr, name("sr:mentionType"), literal(m["type"]))
            entities.add(mr, name("sr:confidence"), literal(float(m["score"])))
            entities.add(mr, name("prov:wasGeneratedBy"), extract)
            self.counts["mentions"] += 1

    def write_boilerplate(self, f: TripleFile) -> None:
        for row in sorted(self.s.graph["boilerplate"], key=lambda r: (r["episode_id"], r["char_start"], r["char_end"])):
            b = self.n.res("boilerplate", stable_id("bp", row["episode_id"], str(row["char_start"]), str(row["char_end"])))
            f.add(b, T, name("sr:BoilerplateSpan"))
            f.add(b, name("sr:episode"), self.n.res("episode", row["episode_id"]))
            f.add(b, name("sr:transcriptVersion"), self.n.res("transcript", self.tv_of[row["episode_id"]]))
            self.span(f, b, row["char_start"], row["char_end"])
            f.add(b, name("prov:wasGeneratedBy"), self.activity("filters"))
            self.counts["boilerplate_spans"] += 1

    def write_entities(self, f: TripleFile) -> None:
        basis = {row["corpus_entity_id"]: row.get("registry_key") for row in self.s.rows("corpus_entities.jsonl")}
        flags = {row["corpus_entity_id"]: row for row in self.s.rows("identity_review.jsonl")}
        resolve, review = self.activity("resolve"), self.activity("review")
        for node in sorted(self.s.graph["nodes"], key=lambda n: n["id"]):
            e = self.n.res("entity", node["id"])
            f.add(e, T, name("sr:Entity"))
            f.add(e, T, self.n.vocab(node["type"]))
            f.add(e, ID, literal(node["id"]))
            f.add(e, name("rdfs:label"), literal(node["label"]))
            f.add(e, name("skos:prefLabel"), literal(node["label"]))
            for alias in sorted(set(node["aliases"]) - {node["label"]}):
                f.add(e, name("skos:altLabel"), literal(alias))
            f.add(e, name("sr:resolutionStatus"), name(f'sr:{node["resolution_status"]}'))
            f.add(e, name("sr:resolutionMethod"), literal(node["resolution_method"]))
            if basis.get(node["id"]):
                f.add(e, name("sr:identityBasis"), literal(basis[node["id"]]))
            f.add(e, name("sr:linkStatus"), name(f'sr:{node["link_status"]}'))
            f.add(e, name("sr:generic"), literal(bool(node.get("generic"))))
            f.add(e, name("sr:mentionCount"), literal(len(node["mentions"])))
            for ep in sorted({self.episode_of[m["passage_id"]] for m in node["mentions"]}):
                f.add(e, name("sr:discussedIn"), self.n.res("episode", ep))
            if node.get("role"):
                f.add(e, name("sr:role"), literal(str(node["role"])))
            if node["id"] in flags:
                for reason in sorted(flags[node["id"]].get("reasons") or {}):
                    f.add(e, name("sr:flaggedForReview"), literal(reason))
                f.add(e, name("sr:excludedFromViews"), literal(bool(flags[node["id"]].get("exclude_from_views"))))
            if node["resolution_status"] == "reviewed":
                f.add(e, name("sr:reviewedBy"), review)
            f.add(e, name("prov:wasGeneratedBy"), resolve)
            self.counts["entities"] += 1
        redirects = {row["from_corpus_entity_id"]: row for row in self.s.rows("redirects.jsonl")}
        for old in sorted(redirects):
            # A merge can lead to an entity that was merged again; follow it to the one kept.
            target, seen = redirects[old]["to_corpus_entity_id"], {old}
            while target not in self.nodes and target in redirects and target not in seen:
                seen.add(target)
                target = redirects[target]["to_corpus_entity_id"]
            m = self.n.res("entity", old)
            f.add(m, T, name("sr:MergedEntity"))
            f.add(m, ID, literal(old))
            f.add(m, name("sr:mergedInto"), self.n.res("entity", target))
            f.add(m, name("sr:reason"), literal(redirects[old]["reason"]))
            f.add(m, name("prov:wasGeneratedBy"), resolve)
            self.counts["merged_entities"] += 1

    def write_links(self, f: TripleFile) -> None:
        from spoken_record.web_export import commons_image

        link, enrich = self.activity("link"), self.activity("enrich")
        candidates = {row["candidate_id"]: row for row in self.s.rows("wikidata_candidates.jsonl")}
        for d in sorted(self.s.rows("link_decisions.jsonl"), key=lambda d: d["decision_id"]):
            x = self.n.res("link", d["decision_id"])
            f.add(self.n.res("entity", d["corpus_entity_id"]), name("sr:externalIdentifier"), x)
            f.add(x, T, name("sr:ExternalIdentifier"))
            f.add(x, ID, literal(d["decision_id"]))
            f.add(x, name("sr:linkStatus"), name(f'sr:{d["decision"]}'))
            if d.get("selected_qid"):
                f.add(x, name("sr:item"), wikidata(d["selected_qid"]))
            if d.get("confidence") is not None:
                f.add(x, name("sr:confidence"), literal(float(d["confidence"])))
            if d.get("margin") is not None:
                f.add(x, name("sr:margin"), literal(float(d["margin"])))
            f.add(x, name("sr:reason"), literal(d["reason"]))
            for cid in d["candidate_ids"]:
                f.add(x, name("sr:candidate"), self.n.res("candidate", cid))
            f.add(x, name("prov:wasGeneratedBy"), link)
            self.counts["link_decisions"] += 1
        for cid in sorted(candidates):
            c, row = self.n.res("candidate", cid), candidates[cid]
            f.add(c, T, name("sr:LinkCandidate"))
            f.add(c, ID, literal(cid))
            f.add(c, name("sr:item"), wikidata(row["qid"]))
            if row.get("label"):
                f.add(c, name("rdfs:label"), literal(row["label"]))
            f.add(c, name("sr:score"), literal(float(row["rank_score"])))
            f.add(c, name("sr:rank"), literal(int(row["retrieval_rank"])))
            self.counts["link_candidates"] += 1
        facts = {row["corpus_entity_id"]: row for row in self.s.rows("entity_facts.jsonl")}
        for node in sorted(self.s.graph["nodes"], key=lambda n: n["id"]):
            if node["link_status"] == "linked" and node.get("qid"):
                reviewed = facts.get(node["id"], {}).get("qid_source") == "reviewed"
                f.add(self.n.res("entity", node["id"]), name("skos:exactMatch" if reviewed else "skos:closeMatch"),
                      wikidata(node["qid"]))
        for ce in sorted(facts):
            row = facts[ce]
            x = self.n.res("facts", ce)
            f.add(self.n.res("entity", ce), name("sr:externalMetadata"), x)
            f.add(x, T, name("sr:ExternalMetadata"))
            life = row.get("life") or {}
            for key, prop in (("start", "sr:lifeStart"), ("end", "sr:lifeEnd")):
                if life.get(key) is not None:
                    f.add(x, name(prop), literal(int(life[key])))
            for key, prop in (("approximate", "sr:approximate"), ("living", "sr:living")):
                if life.get(key) is not None:
                    f.add(x, name(prop), literal(bool(life[key])))
            if life.get("basis"):
                f.add(x, name("sr:basis"), literal(life["basis"]))
            if row.get("is_human") is not None:
                f.add(x, name("sr:isHuman"), literal(bool(row["is_human"])))
            for qid in sorted(row.get("occupation_qids") or []):
                f.add(x, name("sr:occupation"), wikidata(qid))
            if row.get("image") and (image := commons_image(row["image"])):
                f.add(x, name("schema:image"), iri(image["original"]))
            f.add(x, name("prov:wasDerivedFrom"), wikidata(row["qid"]))
            f.add(x, name("prov:wasGeneratedBy"), enrich)
            self.counts["external_metadata"] += 1

    def write_assertions(self, f: TripleFile) -> None:
        from spoken_record.web_export import relation_edges

        shown = {(e["source"], e["predicate"], e["target"])
                 for e in relation_edges(self.s.graph["relations"], self.s.web, self.shown, self.examples)}
        relations, verify = self.activity("relations"), self.activity("verify")
        for r in sorted(self.s.graph["relations"], key=lambda r: r["id"]):
            p = self.s.registry.get(r["predicate"])
            a = self.n.res("assertion", r["id"])
            for cls in ("sr:RelationAssertion", CATEGORY_CLASS[p.category], "sr:ModelGeneratedAssertion"):
                f.add(a, T, name(cls))
            f.add(a, ID, literal(r["id"]))
            f.add(a, name("sr:subject"), self.n.res("entity", r["source"]))
            f.add(a, name("sr:predicate"), self.n.vocab(r["predicate"]))
            f.add(a, name("sr:object"), self.n.res("entity", r["target"]))
            if p.category == "claim":
                f.add(a, name("sr:attributedTo"), self.n.res("entity", r["source"]))
                if p.stance:
                    f.add(a, name("sr:stance"), name(f"sr:{p.stance}"))
            for ep in sorted({ev["episode_id"] for ev in r["evidence"]}):
                f.add(a, name("sr:statedIn"), self.n.res("episode", ep))
            speakers = sorted({(self.episode_of[ev["passage_id"]], label) for ev in r["evidence"]
                               for start, end, labels in self.speakers_in.get(ev["passage_id"], [])
                               if start < ev["context_end"] and end > ev["context_start"] for label in labels})
            for ep, label in speakers:
                f.add(a, name("sr:statedBy"), self.speaker(ep, label))
            f.add(a, name("sr:shownInApp"), literal((r["source"], r["predicate"], r["target"]) in shown))
            if "status" in r:
                f.add(a, name("sr:validationStatus"), name(f"sr:{camel(r['status'])}"))
                for reason in r["checks"]:
                    f.add(a, name("sr:validationReason"), name(f"sr:{camel(reason)}"))
            considered = [ev for ev in r["evidence"] if ev["nli"] == "supported"] if r["decision"] == "supported" else r["evidence"]
            f.add(a, name("sr:dependsOnCoreference"), literal(bool(considered) and all(pronoun(ev) for ev in considered)))
            f.add(a, name("prov:wasGeneratedBy"), relations)
            v = iri(f"{self.n.base}assertion/{r['id']}/verification")
            f.add(a, name("sr:verification"), v)
            f.add(v, T, name("sr:VerificationResult"))
            f.add(v, name("sr:verdict"), name(f'sr:{r["decision"]}'))
            f.add(v, name("sr:reason"), literal(r["reason"]))
            f.add(v, name("sr:confidence"), literal(float(r["confidence"])))
            if r.get("supported_confidence") is not None:
                f.add(v, name("sr:supportedConfidence"), literal(float(r["supported_confidence"])))
            f.add(v, name("prov:wasGeneratedBy"), verify)
            self.counts["assertions"] += 1
            for ev in r["evidence"]:
                x = self.n.res("evidence", ev["candidate_id"])
                f.add(a, name("sr:evidence"), x)
                f.add(x, T, name("sr:EvidenceSpan"))
                f.add(x, ID, literal(ev["candidate_id"]))
                f.add(x, name("sr:passage"), self.n.res("passage", ev["passage_id"]))
                f.add(x, name("sr:episode"), self.n.res("episode", ev["episode_id"]))
                self.span(f, x, ev["context_start"], ev["context_end"])
                f.add(x, name("sr:subjectText"), literal(ev["subject_text"]))
                f.add(x, name("sr:objectText"), literal(ev["object_text"]))
                f.add(x, name("sr:subjectEndpoint"), name(ENDPOINT[ev["subject_kind"]]))
                f.add(x, name("sr:objectEndpoint"), name(ENDPOINT[ev["object_kind"]]))
                f.add(x, name("sr:dependsOnCoreference"), literal(pronoun(ev)))
                f.add(x, name("sr:boilerplate"), literal(bool(ev.get("boilerplate"))))
                f.add(x, name("sr:score"), literal(float(ev["score"])))
                if ev.get("sentence"):
                    f.add(x, name("sr:sentence"), self.n.res("sentence", ev["sentence"]))
                if "function" in ev:
                    f.add(x, name("sr:discourseFunction"), name(f"sr:{camel(ev['function'])}"))
                if "assertive" in ev:
                    f.add(x, name("sr:assertive"), literal(bool(ev["assertive"])))
                for reason in ev.get("reasons", []):
                    f.add(x, name("sr:discourseReason"), literal(reason))
                f.add(x, name("prov:wasGeneratedBy"), relations)
                xv = iri(f"{self.n.base}evidence/{ev['candidate_id']}/verification")
                f.add(x, name("sr:verification"), xv)
                f.add(xv, T, name("sr:VerificationResult"))
                f.add(xv, name("sr:verdict"), name(f'sr:{ev["nli"]}'))
                f.add(xv, name("sr:reason"), literal(ev["nli_reason"]))
                for key, prop in (("entailment", "sr:entailment"), ("contradiction", "sr:contradiction"),
                                  ("reverse_entailment", "sr:reverseEntailment")):
                    if ev.get(key) is not None:
                        f.add(xv, name(prop), literal(float(ev[key])))
                f.add(xv, name("prov:wasGeneratedBy"), verify)
                self.counts["evidence_spans"] += 1

    def write_claims(self, f: TripleFile) -> None:
        """The bounded claims of the discourse step, each with its proposition and parts, and the
        relation between two ideas a claim gives (graph.json "claims", claims.py)."""
        claims = self.s.graph.get("claims")
        if claims is None:
            return
        discourse, verify = self.activity("discourse"), self.activity("verify")
        passages = {p["id"]: p for p in self.s.graph["passages"]}
        non_assertive = set(self.s.graph["provenance"]["non_assertive"])
        for c in claims:
            if c["source"]["entity"] is None and c["source"]["kind"] != "narrator":
                # A pronoun coreference did not resolve: the claim is no one's, and says nothing usable.
                self.counts["claims_without_source"] += 1
                continue
            x = self.n.res("claim", c["id"])
            for cls in ("sr:BoundedClaim", "sr:ModelGeneratedAssertion"):
                f.add(x, T, name(cls))
            f.add(x, ID, literal(c["id"]))
            f.add(x, name("sr:claimFamily"), name(f"sr:{camel(c['family'])}"))
            f.add(x, name("sr:claimForm"), literal(c["form"]))
            f.add(x, name("sr:stance"), name(f"sr:{camel(c['stance'])}"))
            f.add(x, name("sr:discourseFunction"), name(f"sr:{camel(c['function'])}"))
            f.add(x, name("sr:assertive"), literal(c["function"] not in non_assertive))
            f.add(x, name("sr:polarity"), literal(c["polarity"]))
            if c["source"]["entity"]:
                f.add(x, name("sr:attributedTo"), self.n.res("entity", c["source"]["entity"]))
            f.add(x, name("sr:narratorClaim"), literal(c["source"]["kind"] == "narrator"))
            if c["other"] and c["other"]["entity"]:
                f.add(x, name("sr:otherParty"), self.n.res("entity", c["other"]["entity"]))
            f.add(x, name("sr:statedIn"), self.n.res("episode", c["episode_id"]))
            f.add(x, name("sr:passage"), self.n.res("passage", c["passage_id"]))
            f.add(x, name("sr:sentence"), self.n.res("sentence", c["sentence_id"]))
            self.span(f, x, *c["span"])
            for word in c["qualifications"]:
                f.add(x, name("sr:qualifier"), literal(word))
            prop = iri(f"{self.n.base}claim/{c['id']}/proposition")
            f.add(x, name("sr:proposition"), prop)
            f.add(prop, T, name("sr:PhilosophicalProposition"))
            f.add(prop, name("sr:text"), literal(c["proposition"]["text"]))
            self.span(f, prop, *c["proposition"]["span"])
            for role, slot in sorted(c["slots"].items()):
                y = iri(f"{self.n.base}claim/{c['id']}/{role}")
                f.add(x, name("sr:slot"), y)
                f.add(y, T, name("sr:ClaimSlot"))
                f.add(y, name("sr:slotRole"), literal(role))
                f.add(y, name("sr:text"), literal(slot["text"]))
                self.span(f, y, *slot["span"])
                for entity in slot["entities"]:
                    f.add(y, name("sr:about"), self.n.res("entity", entity))
            f.add(x, name("prov:wasGeneratedBy"), discourse)
            self.counts["claims"] += 1
            rel = c["concept_relation"]
            if rel is None or rel["subject"] is None or rel["object"] is None:
                continue
            p = self.s.registry.get(rel["predicate"])
            a = self.n.res("assertion", stable_id("ra", c["id"], rel["predicate"]))
            for cls in ("sr:RelationAssertion", CATEGORY_CLASS[p.category], "sr:ModelGeneratedAssertion"):
                f.add(a, T, name(cls))
            f.add(a, ID, literal(stable_id("ra", c["id"], rel["predicate"])))
            f.add(a, name("sr:subject"), self.n.res("entity", rel["subject"]))
            f.add(a, name("sr:predicate"), self.n.vocab(rel["predicate"]))
            f.add(a, name("sr:object"), self.n.res("entity", rel["object"]))
            f.add(a, name("sr:fromClaim"), x)
            if c["source"]["entity"]:
                f.add(a, name("sr:attributedTo"), self.n.res("entity", c["source"]["entity"]))
            f.add(a, name("sr:statedIn"), self.n.res("episode", c["episode_id"]))
            f.add(a, name("sr:validationStatus"), name(f"sr:{camel(rel['status'])}"))
            if rel["status"] == "withheld":
                f.add(a, name("sr:validationReason"), name("sr:endpointType"))
            f.add(a, name("sr:shownInApp"), literal(rel["status"] == "asserted"))
            f.add(a, name("sr:dependsOnCoreference"), literal(c["source"]["kind"] == "coreference_reference"))
            f.add(a, name("prov:wasGeneratedBy"), discourse)
            verdict = {"supported": "supported", "contradicted": "contradicted"}.get(rel["decision"], "abstain")
            v = iri(f"{self.n.base}assertion/{stable_id('ra', c['id'], rel['predicate'])}/verification")
            f.add(a, name("sr:verification"), v)
            f.add(v, T, name("sr:VerificationResult"))
            f.add(v, name("sr:verdict"), name(f"sr:{verdict}"))
            f.add(v, name("sr:reason"), literal(rel["reason"]))
            if rel["entailment"] is not None:
                f.add(v, name("sr:confidence"), literal(float(rel["entailment"])))
            f.add(v, name("prov:wasGeneratedBy"), verify)
            # The premise the hypothesis was checked against, as the relation's evidence.
            e = iri(f"{self.n.base}claim/{c['id']}/premise")
            f.add(a, name("sr:evidence"), e)
            f.add(e, T, name("sr:EvidenceSpan"))
            f.add(e, ID, literal(f"{c['id']}/premise"))
            f.add(e, name("prov:wasGeneratedBy"), discourse)
            f.add(e, name("sr:passage"), self.n.res("passage", c["passage_id"]))
            f.add(e, name("sr:episode"), self.n.res("episode", c["episode_id"]))
            self.span(f, e, *rel["premise"])
            f.add(e, name("sr:subjectEndpoint"), name("sr:named"))
            f.add(e, name("sr:objectEndpoint"), name("sr:named"))
            f.add(e, name("sr:boilerplate"), literal(False))
            ev = iri(f"{self.n.base}claim/{c['id']}/premise/verification")
            f.add(e, name("sr:verification"), ev)
            f.add(ev, T, name("sr:VerificationResult"))
            f.add(ev, name("sr:verdict"), name(f"sr:{verdict}"))
            f.add(ev, name("sr:reason"), literal(rel["reason"]))
            for key, prop_ in (("entailment", "sr:entailment"), ("contradiction", "sr:contradiction")):
                if rel.get(key) is not None:
                    f.add(ev, name(prop_), literal(float(rel[key])))
            f.add(ev, name("prov:wasGeneratedBy"), verify)
            assert passages[c["passage_id"]]["episode_id"] == c["episode_id"]
            self.counts["concept_relations"] += 1

    def write_associations(self, f: TripleFile) -> None:
        from spoken_record.contextual import qualify, summarize
        from spoken_record.web_export import co_discussed_edges

        graph = self.s.graph
        for row in sorted(graph["co_occurrence"], key=lambda r: r["id"]):
            c = self.n.res("cooccurrence", row["id"])
            f.add(c, T, name("sr:CoOccurrence"))
            f.add(c, ID, literal(row["id"]))
            f.add(c, name("sr:member"), self.n.res("entity", row["source"]))
            f.add(c, name("sr:member"), self.n.res("entity", row["target"]))
            f.add(c, name("sr:count"), literal(int(row["count"])))
            f.add(c, name("sr:episodeCount"), literal(int(row["episodes"])))
            f.add(c, name("sr:pmi"), literal(float(row["pmi"])))
            f.add(c, name("sr:score"), literal(float(row["score"])))
            gaps = [g for g in row.get("gaps") or [] if g is not None]
            if gaps:
                f.add(c, name("sr:closestSentenceGap"), literal(min(gaps)))
            f.add(c, name("prov:wasGeneratedBy"), self.activity("graph"))
            self.counts["co_occurrences"] += 1
        types = {n["id"]: n["type"] for n in graph["nodes"]}
        policy = self.s.web.contextual
        for e in sorted(co_discussed_edges(graph["co_occurrence"], types, self.s.web, self.shown), key=lambda e: e["id"]):
            grade = qualify(summarize(e["evidence"], e.get("gaps"), self.episode_of), policy)
            c = self.n.res("association", e["id"])
            f.add(c, T, name("sr:ContextualAssociation"))
            f.add(c, ID, literal(e["id"]))
            f.add(c, name("sr:qualifies"), self.n.res("cooccurrence", e["id"]))
            f.add(c, name("sr:member"), self.n.res("entity", e["source"]))
            f.add(c, name("sr:member"), self.n.res("entity", e["target"]))
            f.add(c, name("sr:qualification"), name(f"sr:{grade}"))
            f.add(c, name("sr:eligible"), literal(grade != "weak"))
            f.add(c, name("sr:policy"), literal(policy.version))
            for pid in sorted(set(e["evidence"])):
                f.add(c, name("sr:sharedPassage"), self.n.res("passage", pid))
            f.add(c, name("prov:wasGeneratedBy"), self.activity("web"))
            self.counts["contextual_associations"] += 1
        ids = {(row["method"], row["source_passage_id"], row["target_passage_id"]): row["connection_id"]
               for row in self.s.rows("passage_connections.jsonl")}
        for row in sorted(graph["related"], key=lambda r: (r["source"], r["rank"], r["target"])):
            pc = ids.get((row["method"], row["source"], row["target"])) or stable_id("pc", row["method"], row["source"], row["target"])
            x = self.n.res("similarity", pc)
            f.add(x, T, name("sr:PassageSimilarity"))
            f.add(x, ID, literal(pc))
            f.add(x, name("sr:sourcePassage"), self.n.res("passage", row["source"]))
            f.add(x, name("sr:targetPassage"), self.n.res("passage", row["target"]))
            f.add(x, name("sr:score"), literal(float(row["score"])))
            f.add(x, name("sr:rank"), literal(int(row["rank"])))
            f.add(x, name("sr:method"), literal(row["method"]))
            for ce in sorted(row.get("shared_entity_ids") or []):
                f.add(x, name("sr:sharedEntity"), self.n.res("entity", ce))
            f.add(x, name("prov:wasGeneratedBy"), self.activity("discover"))
            self.counts["passage_similarities"] += 1

    def write_provenance(self, f: TripleFile) -> None:
        manifest = self.s.manifest
        build = self.n.res("build", self.n.build_id)
        run = iri(f"{self.n.base}activity/{self.n.build_id}")
        pipeline = iri(f"{self.n.base}agent/spoken-record/{manifest['package_version']}")
        f.add(build, T, name("sr:Build"))
        f.add(build, ID, literal(self.n.build_id))
        f.add(build, name("sr:version"), literal(manifest["package_version"]))
        f.add(build, name("prov:wasGeneratedBy"), run)
        f.add(build, name("sr:sha256"), literal(manifest["artifact_sha256"]["graph.json"]))
        f.add(run, T, name("prov:Activity"))
        f.add(run, name("rdfs:label"), literal(f"corpus build {self.n.build_id}"))
        if value := date_literal(manifest["started_utc"]):
            f.add(run, name("prov:startedAtTime"), value)
        f.add(run, name("prov:wasAssociatedWith"), pipeline)
        f.add(pipeline, T, name("sr:Pipeline"))
        f.add(pipeline, name("rdfs:label"), literal("spoken-record"))
        f.add(pipeline, name("sr:version"), literal(manifest["package_version"]))
        settings = manifest["settings"]
        agents = set()
        for step in sorted({*settings, "graph", "review"} - {"corpus"}):
            a = self.n.activity(step)
            f.add(a, T, name("sr:HumanReview" if step == "review" else "sr:ExtractionActivity"))
            f.add(a, name("rdfs:label"), literal(STEPS.get(step, "reviewed aliases and Wikidata items" if step == "review" else step)))
            if step != "review":
                f.add(a, name("prov:wasInformedBy"), run)
            f.add(a, name("sr:build"), build)
            if step in settings:
                path = settings[step]
                f.add(a, name("sr:settingsSha256"), literal(manifest["settings_sha256"][path]))
                for repo, revision in models_in(json.loads(self.s.settings_bytes[path])):
                    agent = iri(f"{self.n.base}agent/model/{repo}/{revision}")
                    f.add(a, name("prov:wasAssociatedWith"), agent)
                    agents.add((agent, repo, revision))
            if step != "review":
                f.add(a, name("prov:wasAssociatedWith"), pipeline)
            self.counts["activities"] += 1
        for agent, repo, revision in sorted(agents):
            f.add(agent, T, name("sr:Model"))
            f.add(agent, name("sr:repository"), literal(repo))
            f.add(agent, name("sr:revision"), literal(revision))
            self.counts["models"] += 1


def camel(value: str) -> str:
    """An ontology term from a record value: "reported_disagreement" as reportedDisagreement."""
    head, *rest = value.split("_")
    return head + "".join(part.capitalize() for part in rest)


def pronoun(evidence: dict) -> bool:
    return evidence["subject_kind"] == "coreference_reference" or evidence["object_kind"] == "coreference_reference"
