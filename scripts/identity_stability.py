"""Measure how stable corpus entity IDs are when the corpus grows. Read-only experiment.

Runs the identity stage of the current code and settings (name rules, alias and title rules,
corpus_identities with identity refinement; no Wikidata merge) on two episode selections and
compares the corpus ID every shared mention receives. Writes nothing except the two result files
given on the command line; no build, export, episode folder or cache is touched.

    python scripts/identity_stability.py "HoP 230-254" "HoP 101-350" --out /tmp/identity
    (the large selection takes about 10 minutes for 251 episodes)
"""

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from spoken_record.build import catalog_titles, config_of
from spoken_record.consolidation import corpus_identities
from spoken_record.corpus import load_corpus, select_episodes
from spoken_record.episodes import episode_dir, load_episode
from spoken_record.identity_models import IdentityRefinementConfig
from spoken_record.ingestion import read_jsonl, workspace_path
from spoken_record.resolution import name_mentions, resolution_fingerprint, rules_for, validate_aliases
from spoken_record.resolution_models import AliasRule, ResolutionConfig


def identities(root: Path, corpus_name: str, selection: str) -> dict:
    corpus, setup = load_corpus(root, corpus_name)
    chosen = select_episodes(setup, corpus.episode_codes, selection)
    episodes = sorted((load_episode(episode_dir(root, setup.corpus_id, setup, s.source_path)) for s in chosen),
                      key=lambda row: row["bundle"].episode.episode_id)
    started = time.perf_counter()
    records = [row["bundle"].episode for row in episodes]
    passages = [p for row in episodes for p in sorted(row["passages"], key=lambda p: p.index)]
    mentions = sorted((m for row in episodes for m in row["mentions"]),
                      key=lambda m: (m.transcript_version_id, m.char_start, m.char_end, m.type))
    units = [a for row in episodes for a in row["assignments"]]
    resolution, _ = config_of(root, ResolutionConfig, corpus.steps.resolve)
    mentions = name_mentions(mentions, resolution)
    rules = [AliasRule.model_validate(row) for row in read_jsonl(workspace_path(root, resolution.aliases))]
    rules = rules_for(rules, mentions, records)
    rules = rules + title_alias_rules_for(corpus, setup, records, mentions, rules)
    validate_aliases(rules, mentions, records)
    refinement, _ = config_of(root, IdentityRefinementConfig, corpus.steps.refine)
    entities, assignments, *_ = corpus_identities("identity-stability", setup.corpus_id, mentions, passages, units,
                                                  rules, resolution, resolution_fingerprint(resolution, rules), refinement)
    return {"selection": selection, "episodes": len(episodes), "seconds": round(time.perf_counter() - started, 1),
            "mention_to_ce": {a.mention_id: a.corpus_entity_id for a in assignments},
            "ce": {e.corpus_entity_id: [e.type, e.canonical_label, e.mention_count] for e in entities}}


def title_alias_rules_for(corpus, setup, records, mentions, rules):
    from spoken_record.title_spelling import title_alias_rules
    return title_alias_rules(setup.corpus_id, catalog_titles(corpus, setup, records), mentions, rules)


def compare(small: dict, large: dict) -> dict:
    shared = [m for m in small["mention_to_ce"] if m in large["mention_to_ce"]]
    targets = defaultdict(set)
    for m in shared:
        targets[small["mention_to_ce"][m]].add(large["mention_to_ce"][m])
    kept = {c for c, t in targets.items() if t == {c}}
    renamed = {c for c, t in targets.items() if len(t) == 1 and t != {c}}
    by_type = Counter((small["ce"][c][0], c in renamed) for c in targets)
    return {"mentions_shared": len(shared),
            "mentions_same_id": sum(small["mention_to_ce"][m] == large["mention_to_ce"][m] for m in shared),
            "entities_small": len(small["ce"]), "entities_kept": len(kept), "entities_renamed": len(renamed),
            "entities_split": sum(len(t) > 1 for t in targets.values()),
            "renamed_share_by_type": {t: round(by_type[(t, True)] / (by_type[(t, True)] + by_type[(t, False)]), 3)
                                      for t in sorted({k[0] for k in by_type})}}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("small")
    parser.add_argument("large")
    parser.add_argument("--corpus", default="config/hop.json")
    parser.add_argument("--out", type=Path, required=True, help="a folder outside the repository data")
    args = parser.parse_args()
    root = Path(".").resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    runs = []
    for name, selection in (("small", args.small), ("large", args.large)):
        run = identities(root, args.corpus, selection)
        (args.out / f"{name}.json").write_text(json.dumps(run), encoding="utf-8")
        print(f"{selection}: {run['episodes']} episodes, {len(run['ce'])} entities, {run['seconds']} s")
        runs.append(run)
    print(json.dumps(compare(*runs), indent=1))


if __name__ == "__main__":
    main()
