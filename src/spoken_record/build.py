"""The corpus build: joins the episode graphs into one knowledge graph and the app data.

``update`` first brings the selected episode folders up to date (see episodes.py). Each one
already holds the graph of its episode: entities, pronoun links, relations and their NLI
check. The build then does what needs several episodes, always in this order:

1. merge: episode entities into corpus entities, by name and name variants, keeping every
   merge made inside an episode
2. link: Wikidata candidates and decision per corpus entity, then entities of the same type
   with the same Wikidata item become one (the types are set in the corpus config)
3. lift: pronoun links and relations from episode entities to corpus entities, and the
   NLI results of all episodes combined per relation
4. discover: related passages in other episodes, from the stored passage vectors
5. enrich: lifespans, occupations and images from Wikidata
6. graph: the knowledge graph of the build, ``graph.json`` (see graph.py)
7. web: the files the app reads, made from the graph
8. views: the analytical views (centuries, genealogy, fingerprints, concepts in time, atlas),
   computed from the app data (see views/)

Wikidata requests go through the cache in ``data/cache/``. A build is written once to
``data/builds/<id>/`` and never changed.

Merge and link take most of the corpus time. Their result is saved in
``data/cache/checkpoints/<build id>.pickle`` until the build is written, so a run that stops in a
later step and is started again with the same build ID does not redo them. The checkpoint is only
used when the episode folders, the settings of both steps and the code they run are unchanged.
"""

import importlib.metadata
import json
import pickle
import platform
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from spoken_record import __version__
from spoken_record.adapters.base import sha256
from spoken_record.cache import Cache, CachedEncoder
from spoken_record.corpus import load_corpus, select_episodes
from spoken_record.episodes import Models, episode_dir, load_episode, update_episode
from spoken_record.graph import encode as encode_graph
from spoken_record.ingestion import dump_json, dump_jsonl, read_jsonl, workspace_path

BUILD_ROOT = "data/builds"
EXPORT_ROOT = "export"
LOG_ROOT = "data/logs"
CHECKPOINT_ROOT = "data/cache/checkpoints"
# Modules that only run after merge and link. A change in them, the usual fix after a run stops
# late, keeps the checkpoint; a change in any other module of the package voids it.
LATER_MODULES = ("cli.py", "discovery.py", "discovery_models.py", "enrichment.py", "enrichment_models.py",
                 "filters.py", "graph.py", "search_index.py", "validate.py", "views_models.py",
                 "web_export.py", "web_models.py", "views/", "assertion_checks.py")
# How often the build merges again after withdrawing links (assertion_checks.identity_conflicts).
# A withdrawal can show a further one only through a relation the earlier merge had hidden.
MAX_IDENTITY_ROUNDS = 3


class StepTimer:
    """Seconds per step of a run. A step ends when the next one starts. Every message also
    goes to a log file as the run goes, so a run that stops halfway still leaves a record."""

    def __init__(self, progress, log_path: Path | None = None):
        self.progress, self.log_path, self.seconds = progress, log_path, {}
        self.current, self.started = None, 0.0

    def say(self, message: str) -> None:
        self.progress(message)
        if self.log_path is not None:
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {message}\n")

    def start(self, name: str) -> None:
        self.stop()
        self.current, self.started = name, perf_counter()
        self.say(name)

    def stop(self) -> None:
        if self.current is not None:
            self.seconds[self.current] = round(perf_counter() - self.started, 3)
            self.current = None


def config_of(root: Path, model, name: str):
    data = workspace_path(root, name).read_bytes()
    return model.model_validate_json(data), data


def update(root: Path, corpus_name: str, selection: str, build_id: str | None = None, *,
           refresh_wikidata: bool = False, loaders: dict | None = None, progress=print) -> Path:
    """Process the selected episodes that are new or changed, then build the corpus."""
    root, started, now = root.resolve(), perf_counter(), datetime.now(timezone.utc)
    loaders = loaders or {}
    corpus, setup = load_corpus(root, corpus_name)
    if corpus.steps.predicates:
        from spoken_record.predicates import load_problems
        if found := load_problems(lambda path: workspace_path(root, path).read_bytes(), corpus.steps):
            raise ValueError("the predicate registry and the settings disagree: " + "; ".join(found))
    build_id = build_id or f"{setup.corpus_id}-{now:%Y%m%dT%H%M%SZ}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,95}", build_id):
        raise ValueError("build ID must contain only letters, numbers and dashes")
    output = root / BUILD_ROOT / build_id
    export = root / EXPORT_ROOT / f"{build_id}-web"
    if output.exists() or export.exists():
        raise FileExistsError(output if output.exists() else export)
    chosen = select_episodes(setup, corpus.episode_codes, selection)
    log_path = root / LOG_ROOT / f"{build_id}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    steps = StepTimer(progress, log_path)
    steps.say(f"{len(chosen)} episodes selected")

    wikidata = Cache(root / "data/cache/wikidata.sqlite")
    model_cache = Cache(root / "data/cache/models.sqlite")
    if refresh_wikidata:
        wikidata.clear()
    models = Models(root, corpus, model_cache, loaders)
    reports = []
    try:
        steps.start("episodes")
        for number, selected in enumerate(chosen, 1):
            report = update_episode(root, corpus, setup, selected, models)
            reports.append(report)
            steps.say(f"[{number}/{len(chosen)}] {selected.code or selected.source_path}: "
                      + (", ".join(f"{part} {report['seconds'][part]:.1f} s" for part in report["redone"])
                         if report["redone"] else "up to date"))
        steps.start("load episodes")
        episodes = sorted((load_episode(episode_dir(root, setup.corpus_id, setup, s.source_path)) for s in chosen),
                          key=lambda row: row["bundle"].episode.episode_id)
        checkpoint = root / CHECKPOINT_ROOT / f"{build_id}.pickle"
        if refresh_wikidata:
            checkpoint.unlink(missing_ok=True)
        records = build_records(root, corpus, setup, episodes, build_id, wikidata, model_cache, models,
                                loaders, now, timer=steps, checkpoint=checkpoint)
        for warning in records["reports"]["transcript_profile.json"]["warnings"]:
            steps.say(f"warning: {warning['message']}")
        steps.stop()
    except Exception as error:
        steps.say(f"stopped: {error!r}")
        raise
    finally:
        cache_counts = {"wikidata_hits": wikidata.hits, "wikidata_misses": wikidata.misses,
                        "model_hits": model_cache.hits, "model_misses": model_cache.misses}
        wikidata.close()
        model_cache.close()
    steps.say("writing the build")
    write_build(root, output, export, corpus_name, corpus, build_id, chosen, episodes, reports, records,
                cache_counts, now, started, steps.seconds)
    checkpoint.unlink(missing_ok=True)
    steps.say(f"done in {perf_counter() - started:.1f} s")
    return output


def build_records(root, corpus, setup, episodes, run_id, wikidata, model_cache, models, loaders, now, timer,
                  checkpoint: Path | None = None):
    from spoken_record.consolidation import lift_coreference, lift_relations, unit_map
    from spoken_record.discovery import PassageEncoder, compute_discovery
    from spoken_record.discovery_models import DiscoveryConfig
    from spoken_record.enrichment import build_facts, load_reviewed, make_retriever, targets
    from spoken_record.enrichment_models import EnrichmentConfig
    from spoken_record.relation_verification import aggregate
    from spoken_record.relations import build_cooccurrence
    from spoken_record.verification_models import VerificationConfig
    from spoken_record.graph import build_graph
    from spoken_record.web_export import build_web_data
    from spoken_record.web_models import WebExportConfig

    steps = corpus.steps
    episode_records = [row["bundle"].episode for row in episodes]
    transcripts = [row["bundle"].transcript for row in episodes]
    passages = [p for row in episodes for p in sorted(row["passages"], key=lambda p: p.index)]
    mentions = sorted((m for row in episodes for m in row["mentions"]),
                      key=lambda m: (m.transcript_version_id, m.char_start, m.char_end, m.type))
    unit_assignments = [a for row in episodes for a in row["assignments"]]
    sentence_data = sentence_inputs(episodes, passages)

    key = merge_link_key(root, corpus, setup, episodes, run_id)
    state = read_checkpoint(checkpoint, key)
    if state is not None:
        timer.start("merge and link (from checkpoint)")
    else:
        state = merge_and_link(root, corpus, setup, run_id, episode_records, passages, mentions, unit_assignments,
                               wikidata, model_cache, loaders, timer)
        write_checkpoint(checkpoint, key, state)
    (mentions, title_rules, entities, assignments, resolution_decisions, queue, redirects, identity_candidates,
     episode_entities, wikidata_candidates, link_decisions) = (state[name] for name in STATE)

    timer.start("lift")
    evidence = [e for row in episodes for e in row["verification_evidence"]]

    def lift(assignments):
        units = unit_map(unit_assignments, assignments)
        corpus_of_mention = {row.mention_id: row.corpus_entity_id for row in assignments}
        links = lift_coreference([link for row in episodes for link in row["coreference_links"]], units, corpus_of_mention)
        relation_candidates, assertions = lift_relations(
            run_id, [c for row in episodes for c in row["relation_candidates"]], units, corpus_of_mention,
            {link.reference_id: link.corpus_entity_id for link in links})
        accepted = [row for row in relation_candidates if row.decision == "accepted"]
        verification_decisions, supported = aggregate(run_id, accepted, list(assertions), evidence)
        return units, links, relation_candidates, assertions, verification_decisions, supported

    units, links, relation_candidates, assertions, verification_decisions, supported = lift(assignments)
    relation_contexts = [c for row in episodes for c in row["relation_contexts"]]

    timer.start("enrich")
    config, _ = config_of(root, EnrichmentConfig, steps.enrich)
    reviewed = load_reviewed(workspace_path(root, config.reviewed_qids).read_bytes() if config.reviewed_qids else b"")
    facts_retriever = loaders.get("facts", make_retriever)(config)
    facts_retriever.cache = wikidata

    def enrich(entities):
        qids = sorted({qid for qid, _ in targets(list(entities), reviewed, config).values()})
        raw_facts = facts_retriever.fetch(qids) if qids else {}
        if sorted(raw_facts) != qids:
            raise ValueError("retriever did not return exactly the requested QIDs")
        return qids, raw_facts, build_facts(run_id, list(entities), reviewed, raw_facts, now.year, config)

    qids, raw_facts, facts = enrich(entities)

    checked = None
    if steps.discourse:
        # The checks after the merge (assertion_checks.py). A link withdrawn there changes the
        # merge, so everything from the merge on is done again, at most MAX_IDENTITY_ROUNDS times.
        timer.start("assertion checks")
        from spoken_record.assertion_checks import check_assertions, identity_conflicts, weak_links, withdraw
        from spoken_record.discourse_models import DiscourseConfig
        from spoken_record.entity_linking import apply_decisions
        from spoken_record.linking_models import EntityLinkingConfig
        from spoken_record.predicates import PredicateRegistry
        registry, _ = config_of(root, PredicateRegistry, steps.predicates)
        discourse, _ = config_of(root, DiscourseConfig, steps.discourse)
        link_config, _ = config_of(root, EntityLinkingConfig, steps.link)
        readings = {r.candidate_id: r for row in episodes for r in row["relation_readings"]}
        unmerged = state["unmerged"]
        withdrawals, current = [], link_decisions
        for round_ in range(MAX_IDENTITY_ROUNDS + 1):
            checks = check_assertions(run_id, list(assertions), verification_decisions, list(relation_candidates),
                                      evidence, readings, list(entities), {f.corpus_entity_id: f for f in facts},
                                      registry, discourse)
            if round_ == MAX_IDENTITY_ROUNDS:
                break
            linked = apply_decisions(run_id, list(unmerged["entities"]), list(current))
            found = identity_conflicts(run_id, checks, list(assertions), list(relation_candidates), evidence,
                                       {a.mention_id: a.corpus_entity_id for a in unmerged["assignments"]},
                                       weak_links(linked, current, wikidata_candidates), current, registry.chronology)
            if not found:
                break
            withdrawals = sorted(withdrawals + found, key=lambda w: w.corpus_entity_id)
            current = withdraw(link_decisions, withdrawals)
            timer.say(f"withdrew {len(found)} Wikidata links whose lifetimes the relations contradict; merging again")
            entities, assignments, resolution_decisions, redirects, _ = merge_linked(
                run_id, corpus, link_config, unmerged, identity_candidates, current, wikidata_candidates)
            units, links, relation_candidates, assertions, verification_decisions, supported = lift(assignments)
            qids, raw_facts, facts = enrich(entities)
        checked = {"checks": checks, "withdrawals": withdrawals, "registry": registry, "discourse": discourse}
    cooccurrence = build_cooccurrence(run_id, passages, mentions, list(assignments))

    timer.start("filters")
    boilerplate, generic = filter_records(root, corpus, episodes, list(entities), list(assignments), mentions)

    config, _ = config_of(root, DiscoveryConfig, steps.discover)
    stored = {item["input_sha256"]: {k: v for k, v in item.items() if k not in ("passage_id", "input_sha256")}
              for row in episodes for item in row["embeddings"]}
    # Passages with boilerplate get a shorter text, which the episode folder has no vector for.
    fresh = CachedEncoder(model_cache, "mpnet-passage", {"repo_id": config.repo_id, "revision": config.revision,
                          "max_tokens": config.max_tokens, "batch_size": config.batch_size},
                          # Bound now: `config` is reused for later steps, and the views ask this
                          # encoder for vectors long after, when it may first have to load.
                          lambda discovery=config: loaders.get("passage_encoder", PassageEncoder)(root, discovery))

    def encode(texts):
        missing = [text for text in texts if sha256(text.encode()) not in stored]
        if missing:
            stored.update({sha256(text.encode()): item for text, item in zip(missing, fresh.encode(missing), strict=True)})
        return [stored[sha256(text.encode())] for text in texts]

    timer.start("roles")
    roles = role_records(root, corpus, passages, mentions, list(entities), list(assignments), boilerplate, generic,
                         fresh.encode, sentence_data)

    timer.start("discover")
    identity = (episode_records, transcripts, passages, mentions, list(episode_entities), list(entities),
                list(assignments), list(queue))
    exclusions = [{"transcript_version_id": tv, "char_start": start, "char_end": end, "review_status": "automatic"}
                  for tv, spans in sorted(boilerplate.items()) for start, end in spans]
    _, _, connections, _ = compute_discovery(identity, exclusions, config, encode)

    timer.start("graph")
    interpretation = None
    if checked is not None:
        interpretation = interpretation_of(episodes, checked["checks"], links, mentions, assignments,
                                           discourse_provenance(checked["registry"], checked["discourse"],
                                                                config_of(root, VerificationConfig, steps.verify)[0]))
    graph = build_graph(run_id, setup.corpus_id, episode_records, passages, mentions, list(entities),
                        list(assignments), list(relation_candidates), list(assertions), evidence,
                        verification_decisions, facts, connections, boilerplate, generic,
                        [segment for row in episodes for segment in row["bundle"].segments], roles,
                        sentence_data["bounds"], interpretation)

    timer.start("web")
    config, _ = config_of(root, WebExportConfig, steps.web)
    from spoken_record.identity_review import review
    identity_review = review(graph, config.identity_review,
                             [row if isinstance(row, dict) else row.model_dump(mode="json") for row in identity_candidates])
    web_files = build_web_data(graph, config, identity_review)

    if steps.search:
        # Vectors for asking questions in the app. They come from a model, so validation can
        # only check their hash, not redo them from graph.json.
        timer.start("search")
        from spoken_record.search_index import SearchConfig, search_payload
        from spoken_record.web_export import encode as encode_web
        config, _ = config_of(root, SearchConfig, steps.search)
        search_encoder = CachedEncoder(model_cache, "minilm-search", {"repo_id": config.repo_id, "revision": config.revision,
                                       "max_tokens": config.max_tokens, "batch_size": config.batch_size},
                                       lambda: loaders.get("search_encoder", PassageEncoder)(root, config))
        web_files["search.json"] = encode_web(search_payload(config, graph["passages"], graph["nodes"], search_encoder.encode))

    if steps.views:
        timer.start("views")
        from spoken_record.views import read_app_data, view_encoder, view_files
        from spoken_record.views_models import ViewsConfig
        config, _ = config_of(root, ViewsConfig, steps.views)
        web_files.update(view_files(read_app_data(web_files), config, view_encoder(fresh), model_cache))
    web_files["capabilities.json"] = capability_file(web_files)
    from spoken_record.web_export import split_large
    web_files = split_large(web_files)

    return {
        "jsonl": {
            "episode_entities.jsonl": episode_entities, "corpus_entities.jsonl": entities,
            "assignments.jsonl": assignments, "resolution_decisions.jsonl": resolution_decisions,
            "review_queue.jsonl": queue, "identity_candidates.jsonl": identity_candidates,
            "title_alias_rules.jsonl": title_rules,
            "redirects.jsonl": redirects, "episode_entity_map.jsonl": [
                {"episode_entity_id": unit, "corpus_entity_id": target} for unit, target in sorted(units.items())],
            "wikidata_candidates.jsonl": wikidata_candidates, "link_decisions.jsonl": link_decisions,
            "coreference_links.jsonl": links, "relation_contexts.jsonl": relation_contexts,
            "relation_candidates.jsonl": relation_candidates, "relation_assertions.jsonl": assertions,
            "cooccurrence_edges.jsonl": cooccurrence, "verification_evidence.jsonl": evidence,
            "verification_decisions.jsonl": verification_decisions, "verified_assertions.jsonl": supported,
            "passage_connections.jsonl": connections, "wikidata_entities.jsonl": [raw_facts[q] for q in qids],
            "discourse_roles.jsonl": roles, "identity_review.jsonl": identity_review,
            "entity_facts.jsonl": facts,
            **({"assertion_checks.jsonl": checked["checks"], "identity_withdrawals.jsonl": checked["withdrawals"],
                "relation_readings.jsonl": [r for row in episodes for r in row["relation_readings"]],
                "claims.jsonl": [c for row in episodes for c in row["claims"]],
                "concept_checks.jsonl": [c for row in episodes for c in row["concept_checks"]]}
               if checked is not None else {})},
        "graph": graph,
        "web": web_files,
        "reports": {"transcript_profile.json": transcript_report(episodes)},
    }


def capability_file(files: dict[str, bytes]) -> bytes:
    """capabilities.json from the other app data files (capabilities.py), before they are split."""
    from spoken_record.capabilities import NEEDED, capabilities
    from spoken_record.web_export import encode
    return encode(capabilities({name: json.loads(files[name]) for name in NEEDED if name in files},
                               set(files) - {"capabilities.json"}))


def sentence_inputs(episodes, passages) -> dict:
    """What the later steps take from the sentences of the episode folders: the boundaries inside each
    passage and each episode's language as given (sentences.py, languages.py)."""
    from spoken_record.sentences import passage_bounds
    return {"bounds": passage_bounds([s for row in episodes for s in row["sentences"]], passages),
            "languages": {row["bundle"].episode.episode_id: row["bundle"].episode.language for row in episodes}}


def transcript_report(episodes) -> dict:
    """The transcript profiles of the chosen episodes, added up, and each of them."""
    from spoken_record.sentences import corpus_profile
    profiles = sorted((row["transcript_profile"] for row in episodes), key=lambda p: p["episode_id"])
    return {**corpus_profile(profiles), "per_episode": profiles}


STATE = ("mentions", "title_rules", "entities", "assignments", "resolution_decisions", "queue", "redirects",
         "identity_candidates", "episode_entities", "wikidata_candidates", "link_decisions")


def merge_and_link(root, corpus, setup, run_id, episode_records, passages, mentions, unit_assignments,
                   wikidata, model_cache, loaders, timer) -> dict:
    """Steps 1 and 2: corpus entities by name, their Wikidata links, and merges by Wikidata item."""
    from spoken_record.consolidation import corpus_identities
    from spoken_record.entity_linking import (MpnetEncoder, WikidataRetriever,
                                              linking_inputs, make_decisions, retrieve_and_score)
    from spoken_record.identity_models import IdentityRefinementConfig
    from spoken_record.linking_models import EntityLinkingConfig
    from spoken_record.resolution import name_mentions, resolution_fingerprint, resolve_records, rules_for, validate_aliases
    from spoken_record.resolution_models import AliasRule, ResolutionConfig
    from spoken_record.title_spelling import title_alias_rules

    steps = corpus.steps
    timer.start("merge")
    resolution, _ = config_of(root, ResolutionConfig, steps.resolve)
    mentions = name_mentions(mentions, resolution)
    rules = [AliasRule.model_validate(row) for row in read_jsonl(workspace_path(root, resolution.aliases))]
    rules = rules_for(rules, mentions, episode_records)
    title_rules = title_alias_rules(setup.corpus_id, catalog_titles(corpus, setup, episode_records), mentions, rules)
    rules = rules + title_rules
    validate_aliases(rules, mentions, episode_records)
    refinement, _ = config_of(root, IdentityRefinementConfig, steps.refine)
    entities, assignments, resolution_decisions, queue, redirects, identity_candidates = corpus_identities(
        run_id, setup.corpus_id, mentions, passages, unit_assignments, rules, resolution,
        resolution_fingerprint(resolution, rules), refinement)
    episode_entities = resolve_records(run_id, setup.corpus_id, mentions, passages, rules, resolution,
                                       resolution_fingerprint(resolution, rules))[0]

    unmerged = {"entities": list(entities), "assignments": list(assignments),
                "resolution_decisions": list(resolution_decisions), "redirects": list(redirects)}

    timer.start("link")
    config, _ = config_of(root, EntityLinkingConfig, steps.link)
    eligible, contexts, _ = linking_inputs(list(entities), mentions, list(assignments), passages, config)
    retriever = loaders.get("wikidata", WikidataRetriever)(config)
    retriever.cache = wikidata
    encoder = CachedEncoder(model_cache, "mpnet-link",
        {"repo_id": config.embedding_repo_id, "revision": config.embedding_revision,
         "max_tokens": config.embedding_max_tokens, "device": config.embedding_device},
        lambda: loaders.get("link_encoder", MpnetEncoder)(config))
    wikidata_candidates = retrieve_and_score(run_id, eligible, contexts, config, retriever, encoder)
    link_decisions = make_decisions(run_id, eligible, list(wikidata_candidates), config)
    if corpus.merge_by_wikidata:
        timer.start("merge by Wikidata item")
    entities, assignments, resolution_decisions, redirects, _ = merge_linked(
        run_id, corpus, config, unmerged, identity_candidates, link_decisions, wikidata_candidates)

    return {"mentions": mentions, "title_rules": title_rules, "entities": list(entities), "assignments": list(assignments),
            "resolution_decisions": list(resolution_decisions), "queue": list(queue), "redirects": list(redirects),
            "identity_candidates": list(identity_candidates), "episode_entities": list(episode_entities),
            "wikidata_candidates": list(wikidata_candidates), "link_decisions": list(link_decisions),
            # The corpus entities before the links, for the identity checks (assertion_checks.py).
            "unmerged": unmerged}


def merge_linked(run_id, corpus, config, unmerged, identity_candidates, link_decisions, wikidata_candidates):
    """The corpus entities with their Wikidata links, merged by item, from the entities before the
    links (``unmerged``). Also returns the entities as linked before that merge."""
    from spoken_record.consolidation import merge_by_wikidata, retyped_by_namesake, supported_by_namesake
    from spoken_record.entity_linking import apply_decisions

    linked = list(apply_decisions(run_id, list(unmerged["entities"]), list(link_decisions)))
    if not corpus.merge_by_wikidata:
        return linked, list(unmerged["assignments"]), list(unmerged["resolution_decisions"]), list(unmerged["redirects"]), linked
    supported = supported_by_namesake(linked, link_decisions, wikidata_candidates,
                                      config.linked_threshold, corpus.merge_by_wikidata, config.type_weight)
    supported.update(retyped_by_namesake(linked, corpus.merge_by_wikidata))
    entities, assignments, resolution_decisions, redirects = merge_by_wikidata(
        run_id, linked, list(unmerged["assignments"]), list(unmerged["resolution_decisions"]),
        list(unmerged["redirects"]), identity_candidates, link_decisions, corpus.merge_by_wikidata, supported)
    return list(entities), list(assignments), list(resolution_decisions), list(redirects), linked


def interpretation_of(episodes, checks, links, mentions, assignments, provenance) -> dict:
    """What graph.py needs of the discourse step and the checks after the merge."""
    return {"sentences": [s for row in episodes for s in row["sentences"]],
            "readings": {r.candidate_id: r for row in episodes for r in row["relation_readings"]},
            "checks": {c.assertion_id: c for c in checks},
            "claims": [c for row in episodes for c in row["claims"]],
            "concept_checks": [c for row in episodes for c in row["concept_checks"]],
            "links": list(links), "mentions": list(mentions), "assignments": list(assignments),
            "provenance": provenance}


def discourse_provenance(registry, discourse, verification) -> dict:
    """The models and settings behind the readings and the checks (master plan 4.6)."""
    from spoken_record.assertion_checks import METHOD
    return {"discourse": "discourse/1", "claims": "claims/1", "checks": METHOD,
            "parser": {"model": discourse.parser, "version": discourse.parser_version},
            "nli": {"repo_id": verification.repo_id, "revision": verification.revision},
            "registry": registry.version, "non_assertive": list(discourse.non_assertive),
            "assertive_for_arguments": list(discourse.assertive_for_arguments),
            "review": "machine"}


def merge_link_key(root, corpus, setup, episodes, run_id) -> str:
    """Hash of everything merge and link depend on, apart from the Wikidata cache."""
    from spoken_record.resolution_models import ResolutionConfig

    steps = corpus.steps
    package = Path(__file__).parent
    code = {str(path.relative_to(package)): sha256(path.read_bytes()) for path in sorted(package.rglob("*.py"))
            if not str(path.relative_to(package)).startswith(LATER_MODULES)}
    names = {steps.resolve, steps.refine, steps.link, config_of(root, ResolutionConfig, steps.resolve)[0].aliases}
    settings = {name: sha256(workspace_path(root, name).read_bytes()) for name in sorted(names)}
    folders = sorted(sha256(json.dumps(row["manifest"], sort_keys=True).encode()) for row in episodes)
    titles = catalog_titles(corpus, setup, [row["bundle"].episode for row in episodes])
    return sha256(json.dumps({"run_id": run_id, "code": code, "settings": settings, "episodes": folders,
                              "corpus": corpus.model_dump(mode="json"), "titles": titles}, sort_keys=True).encode())


def read_checkpoint(path: Path | None, key: str) -> dict | None:
    if path is None or not path.is_file():
        return None
    with path.open("rb") as handle:
        saved = pickle.load(handle)
    return saved["state"] if saved.get("key") == key else None


def write_checkpoint(path: Path | None, key: str, state: dict) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    with partial.open("wb") as handle:
        pickle.dump({"key": key, "state": state}, handle, protocol=pickle.HIGHEST_PROTOCOL)
    partial.replace(path)


def catalog_titles(corpus, setup, episodes) -> list[str]:
    """The titles of the chosen episodes and of every metadata row, each once."""
    titles = [e.title for e in episodes if e.title]
    titles += [str(row[name]) for row in setup.metadata_rows for name in corpus.title_fields if row.get(name)]
    return list(dict.fromkeys(titles))


def filter_records(root, corpus, episodes, entities, assignments, mentions):
    """Boilerplate spans per transcript version and the IDs of generic entities."""
    from spoken_record.filters import FiltersConfig
    if not corpus.steps.filters:
        return {}, set()
    settings, _ = config_of(root, FiltersConfig, corpus.steps.filters)
    return filters_from(settings, episodes, entities, assignments, mentions)


def filters_from(settings, episodes, entities, assignments, mentions):
    """The filters over the episode folders' records; the build and validation share it."""
    from spoken_record.filters import boilerplate_spans, case_attested, generic_entities
    from spoken_record.sentences import case_reliable, transcript_spans
    bundles = [row["bundle"] for row in episodes]
    spans = transcript_spans([s for row in episodes for s in row["sentences"]], bundles)
    reliable_episodes = case_reliable([row["transcript_profile"] for row in episodes])
    reliable = {b.transcript.transcript_version_id for b in bundles if b.episode.episode_id in reliable_episodes}
    return (boilerplate_spans(bundles, settings.boilerplate, spans),
            generic_entities(entities, settings.generic, case_attested(assignments, mentions, reliable)))


def role_records(root, corpus, passages, mentions, entities, assignments, boilerplate, generic, encode,
                 sentences=None) -> list[dict]:
    """Entities used as a named example of something else (roles.py), from the mentions outside
    boilerplate, as the graph keeps them."""
    from spoken_record.filters import FiltersConfig
    from spoken_record.graph import occurrences
    from spoken_record.roles import example_roles
    if not corpus.steps.filters:
        return []
    settings, _ = config_of(root, FiltersConfig, corpus.steps.filters)
    if settings.examples is None:
        return []
    found = occurrences(passages, mentions, assignments, boilerplate, defaultdict(int))
    nodes = [{"id": e.corpus_entity_id, "type": e.type, "generic": e.corpus_entity_id in generic,
              "mentions": found.get(e.corpus_entity_id, [])} for e in entities]
    texts = {p.passage_id: {"text": p.text, "episode_id": p.episode_id} for p in passages}
    if sentences is not None:
        for p in passages:
            texts[p.passage_id].update(bounds=sentences["bounds"][p.passage_id],
                                       language=sentences["languages"][p.episode_id])
    return example_roles(nodes, texts, settings.examples, encode)


def settings_files(root, corpus, corpus_name) -> list[str]:
    """The corpus config, the settings of every step and the files they name."""
    from spoken_record.enrichment_models import EnrichmentConfig
    from spoken_record.extraction_models import ExtractionConfig
    from spoken_record.resolution_models import ResolutionConfig

    steps = corpus.steps
    paths = {corpus_name, corpus.profile, *(path for path in steps.model_dump().values() if path)}
    paths.add(config_of(root, ExtractionConfig, steps.extract)[0].labels_config)
    paths.add(config_of(root, ResolutionConfig, steps.resolve)[0].aliases)
    reviewed = config_of(root, EnrichmentConfig, steps.enrich)[0].reviewed_qids
    if reviewed:
        paths.add(reviewed)
    return sorted(paths)


def selection_rows(chosen, episodes) -> list[dict]:
    """Each selected episode with the folder it was built from. Paired by transcript path,
    because the selection keeps the order it was written in ("HoP 230-254, HAP 54") and the
    episodes are sorted."""
    by_path = {row["manifest"]["source_path"]: row for row in episodes}
    return [{"code": s.code, "source_path": s.source_path,
             "episode_id": by_path[s.source_path]["bundle"].episode.episode_id,
             "episode_folder_sha256": sha256(json.dumps(by_path[s.source_path]["manifest"], sort_keys=True).encode())}
            for s in chosen]


def write_build(root, output, export, corpus_name, corpus, build_id, chosen, episodes, reports, records,
                cache_counts, now, started, step_seconds):
    output.mkdir(parents=True)
    for name, rows in records["jsonl"].items():
        dump_jsonl(output / name, list(rows))
    (output / "graph.json").write_bytes(encode_graph(records["graph"]))
    dump_json(output / "selection.json", {"episodes": selection_rows(chosen, episodes)})
    settings = {"corpus": corpus_name, **{name: path for name, path in corpus.steps.model_dump().items() if path}}
    # A copy of every settings file goes into the build, so it can be checked later even
    # after the settings were edited.
    copies = settings_files(root, corpus, corpus_name)
    for path in copies:
        target = output / "settings" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(workspace_path(root, path).read_bytes())
    support = {path: sha256(workspace_path(root, path).read_bytes()) for path in copies}
    for name, report in records.get("reports", {}).items():
        dump_json(output / name, report)
    names = sorted([*records["jsonl"], *records.get("reports", {}), "selection.json", "graph.json",
                    *(f"settings/{path}" for path in copies)])
    code_root = Path(__file__).parent
    manifest = {"schema_version": 1, "stage": "corpus_build", "build_id": build_id, "status": "complete",
        "package_version": __version__, "started_utc": now.isoformat(),
        "elapsed_seconds": round(perf_counter() - started, 4), "python": platform.python_version(),
        "export": str(export.relative_to(root)), "settings": settings, "settings_sha256": support, "episodes": reports, "cache": cache_counts,
        "step_seconds": step_seconds,
        "transcript_warnings": {w["code"]: len(w["episodes"])
                                for w in records.get("reports", {}).get("transcript_profile.json", {}).get("warnings", [])},
        "counts": json.loads(records["web"]["summary.json"]),
        "code_sha256": {str(p.relative_to(code_root)): sha256(p.read_bytes()) for p in sorted(code_root.rglob("*.py"))},
        "artifact_sha256": {name: sha256((output / name).read_bytes()) for name in names}}
    dump_json(output / "manifest.json", manifest)

    for name, data in records["web"].items():
        path = export / "data" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    from spoken_record.web_export import SCHEMA_VERSION
    dump_json(export / "manifest.json", {"schema_version": SCHEMA_VERSION, "stage": "export_web",
        "run_id": f"{build_id}-web", "status": "complete", "package_version": __version__,
        "started_utc": now.isoformat(), "build": str(output.relative_to(root)),
        "build_manifest_sha256": sha256((output / "manifest.json").read_bytes()),
        "dependencies": {"pydantic": importlib.metadata.version("pydantic")},
        "counts": json.loads(records["web"]["summary.json"]),
        "artifact_sha256": {f"data/{name}": sha256(data) for name, data in sorted(records["web"].items())}})
