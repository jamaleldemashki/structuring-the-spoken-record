"""The build as an Open Knowledge Format bundle (OKF v0.3, SPEC.md at commit 527e81a of
github.com/open-knowledge-format/open-knowledge-format, 2026-11-18).

OKF is a folder of Markdown files with YAML front matter: a file whose front matter has a `type`
is a concept, its path without `.md` is its id, links are ordinary Markdown links, and a sentence
names its source with a footnote whose label is the id of an entry in `sources` (SPEC 3, 4, 5.1,
6). OKF has no typed relationships yet (SPEC 12.2: "Use links, path fields, and extension keys
until the community agrees on one form"), so a relation is a link under a heading that names the
predicate, and the same relation is kept with its direction, verdict and evidence in the
extension key `x-spoken-record-relations`.

    index.md                       the bundle (okf_version, title, description), what is where
    log.md                         when it was made, from which build
    about/reading-this-bundle.md   what "stated", "discussed together" and the identity statuses mean
    episodes/<code>.md             one episode: title, links, passages with their text and the
                                   passages of other episodes the build found related
    entities/<type>/<name>--<id>.md one entity: what the podcast states about it, with footnotes to
                                   the passages; what it is discussed together with (not a statement);
                                   its episodes; its Wikidata item and lifespan, attributed to Wikidata
    predicates/<id>.md             what a predicate means (the registry)

The naming, the escaping and the link check come from the archived Obsidian export (prototype 1,
archive/code/src/spoken_record/vault.py), with standard Markdown links instead of wiki links,
which are not links in OKF.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path, PurePosixPath
from urllib.parse import quote

OKF_VERSION = "0.3"
PRODUCER = "spoken-record"
X = "x-spoken-record"
LINK = re.compile(r"(?<!!)\[(?:[^\[\]\\]|\\.)*\]\(([^)\s]+)\)")
FOOTNOTE_USE = re.compile(r"\[\^([^\]\s]+)\](?!:)")


# -- text, names and links (from the archived vault export) ------------------------------------

def markdown_text(value: str) -> str:
    """Transcript text as plain text: no links, emphasis, headings or lists made from it."""
    value = value.replace("\\", "\\\\")
    value = re.sub(r"([\[\]*_`$<>|#~])", r"\\\1", value)
    value = re.sub(r"(?m)^( {0,3})(>|[-+=])(?=\s|$)", r"\1\\\2", value)
    value = re.sub(r"(?m)^( {0,3})(\d+)([.)])(?=\s)", r"\1\2\\\3", value)
    return value


def link_text(value: str) -> str:
    return markdown_text(value).replace("\n", " ")


def slug(value: str, fallback: str) -> str:
    """ASCII file-name part: accents removed, everything else a dash, lower case (so two names
    never differ only by case, SPEC 3)."""
    ascii_ = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    out = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")[:60].strip("-")
    return out or fallback


def timecode(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def relative(source: str, target: str) -> str:
    """Link from one bundle file to another (both bundle paths), percent-encoded (SPEC 6)."""
    start = PurePosixPath(source).parent
    parts_from, parts_to = start.parts, PurePosixPath(target).parts
    common = 0
    while common < min(len(parts_from), len(parts_to)) and parts_from[common] == parts_to[common]:
        common += 1
    path = "/".join([".."] * (len(parts_from) - common) + list(parts_to[common:]))
    return quote(path, safe="/#-._~")


def front_matter(fields: dict) -> str:
    """YAML front matter. Every value is written as JSON, which YAML 1.2 reads as the same value,
    so strings that look like numbers or dates stay strings (SPEC 4)."""
    lines = ["---"]
    for key, value in fields.items():
        if value is None or value == [] or value == {}:
            continue
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    return "\n".join([*lines, "---", ""])


# -- the bundle ----------------------------------------------------------------------------------

class Bundle:
    def __init__(self, source, config, writer):
        from spoken_record.web_export import episode_title

        self.s, self.config, self.w = source, config, writer
        graph = source.graph
        self.site = source.web.site
        self.generated = {"by": f"{PRODUCER}/{source.manifest['package_version']}", "at": source.manifest["started_utc"]}
        self.base = config.base_iri
        self.episodes = {e["id"]: e for e in graph["episodes"]}
        self.passages = {p["id"]: p for p in graph["passages"]}
        self.nodes = {n["id"]: n for n in graph["nodes"]}
        self.titles = {e["id"]: episode_title(e, self.site) for e in graph["episodes"]}
        self.codes = writer.codes
        plural = {t.type: t.plural for t in self.site.entity_types}
        self.type_folder = {t: slug(plural.get(t, f"{t}s"), "entities") for t in {n["type"] for n in graph["nodes"]}}
        self.files: dict[str, str] = {}
        self.paths = self.name_files()
        self.display = self.display_names()

    def name_files(self) -> dict[str, str]:
        """Bundle path of every episode, entity and predicate. An entity's name carries the start
        of its id, so two entities with one name (two Alexanders) get two files and the path stays
        the same while the id does; the id is lengthened until every path is unique."""
        paths = {}
        taken = defaultdict(list)
        for ep_id in sorted(self.episodes):
            taken[f"episodes/{slug(self.codes[ep_id], 'episode')}"].append(ep_id)
        for path, ids in taken.items():
            for ep_id in ids:
                paths[ep_id] = f"{path}.md" if len(ids) == 1 else f"{path}--{ep_id.split('-')[-1][:8]}.md"
        for length in (8, 12, 24):
            names = {n["id"]: f"entities/{self.type_folder[n['type']]}/{slug(n['label'], 'entity')}--{n['id'].split('-')[-1][:length]}.md"
                     for n in self.nodes.values()}
            if len(set(names.values())) == len(names):
                break
        else:
            raise ValueError("entity ids do not give unique file names")
        paths.update(names)
        for p in self.s.registry.predicates:
            paths[f"predicate:{p.id}"] = f"predicates/{slug(p.id, 'predicate')}.md"
        if len(set(paths.values())) != len(paths):
            raise ValueError("bundle paths are not unique")
        return paths

    def display_names(self) -> dict[str, str]:
        """How a link to an entity reads. A name several entities share gets the type and the first
        episode, then the id if that is still not enough, so two links never look the same."""
        groups = defaultdict(list)
        for n in self.nodes.values():
            groups[n["label"].casefold()].append(n)
        out = {}
        for members in groups.values():
            if len(members) == 1:
                out[members[0]["id"]] = members[0]["label"]
                continue
            named = {}
            for n in members:
                first = min((self.codes[e] for e in n.get("episode_ids") or []), default=None)
                named[n["id"]] = f"{n['label']} ({n['type']}" + (f", first in {first})" if first else ")")
            seen = defaultdict(int)
            for value in named.values():
                seen[value] += 1
            out.update({ce: value if seen[value] == 1 else f"{value[:-1]}, {ce})" for ce, value in named.items()})
        return out

    def link(self, here: str, key: str, label: str, anchor: str | None = None) -> str:
        return f"[{link_text(label)}]({relative(here, self.paths[key])}{'#' + anchor if anchor else ''})"

    def passage_title(self, pid: str) -> str:
        p = self.passages[pid]
        at = timecode(p["start_s"])
        return f"{self.codes[p['episode_id']]}, passage {p['index'] + 1}" + (f" at {at}" if at else "")

    def write(self, out: Path) -> dict:
        self.write_episodes()
        self.write_entities()
        self.write_predicates()
        self.write_about()
        self.write_indexes()
        for path, text in sorted(self.files.items()):
            target = out / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return check_bundle(out)

    # -- concept files ---------------------------------------------------------------------------

    def write_episodes(self) -> None:
        by_episode = defaultdict(list)
        for p in self.passages.values():
            by_episode[p["episode_id"]].append(p)
        related = defaultdict(list)
        for r in self.s.graph["related"]:
            related[r["source"]].append((r["rank"], r["target"]))
        for ep_id, e in sorted(self.episodes.items()):
            here = self.paths[ep_id]
            passages = sorted(by_episode[ep_id], key=lambda p: p["index"])
            meta = {"type": "Podcast Episode", "title": f"{self.codes[ep_id]}: {self.titles[ep_id]}",
                    "description": f"Episode of {self.site.title} with {len(passages)} passages"
                                   + (f", published {e['publication_date'][:10]}." if e.get("publication_date") else "."),
                    "resource": e.get("source_url") or e.get("audio_url"), "generated": self.generated,
                    f"{X}-id": ep_id, f"{X}-iri": f"{self.base}episode/{ep_id}",
                    f"{X}-audio": e.get("audio_url"), f"{X}-facets": e.get("facets") or None}
            body = [f"# {link_text(meta['title'])}", ""]
            if e.get("audio_url"):
                body += [f"[Listen to the episode]({e['audio_url']})" + (f" · [episode page]({e['source_url']})" if e.get("source_url") else ""), ""]
            for p in passages:
                at = timecode(p["start_s"])
                body += [f"## Passage {p['index'] + 1}" + (f" ({at})" if at else ""), "", f'<a id="{p["id"]}"></a>', ""]
                if self.w.include_text:
                    body += [markdown_text(p["text"].strip()), ""]
                if related.get(p["id"]):
                    body += ["Related passages: " + ", ".join(
                        f"[{link_text(self.passage_title(t))}]({relative(here, self.paths[self.passages[t]['episode_id']])}#{t})"
                        for _, t in sorted(related[p["id"]])) + ".", ""]
            self.files[here] = front_matter(meta) + "\n".join(body)

    def write_entities(self) -> None:
        from spoken_record.contextual import qualify, summarize
        from spoken_record.web_export import co_discussed_edges

        graph = self.s.graph
        episode_of = self.w.episode_of
        supported = [r for r in graph["relations"] if r["decision"] == "supported" and r.get("status") != "withheld"]
        outgoing, incoming = defaultdict(list), defaultdict(list)
        for r in supported:
            outgoing[r["source"]].append(r)
            incoming[r["target"]].append(r)
        # Found and supported by NLI, then withheld by the checks after the merge: listed with the
        # reasons, for inspection, not as statements.
        withheld = defaultdict(list)
        for r in graph["relations"]:
            if r.get("status") == "withheld":
                withheld[r["source"]].append(r)
        non_assertive = set((graph.get("provenance") or {}).get("non_assertive", []))
        claims_of = defaultdict(list)
        for c in graph.get("claims", []):
            if c["source"]["entity"] and c["function"] not in non_assertive:
                claims_of[c["source"]["entity"]].append(c)
        types = {n["id"]: n["type"] for n in graph["nodes"]}
        partners = defaultdict(list)
        order = {"close": 0, "adjacent": 1, "repeated": 2, "unknown": 3, "weak": 4}
        for e in co_discussed_edges(graph["co_occurrence"], types, self.s.web, self.w.shown):
            grade = qualify(summarize(e["evidence"], e.get("gaps"), episode_of), self.s.web.contextual)
            if grade != "weak":
                for a, b in ((e["source"], e["target"]), (e["target"], e["source"])):
                    partners[a].append((order[grade], -e["count"], self.display[b], b, grade, e["count"]))
        by_label = defaultdict(list)
        for n in self.nodes.values():
            by_label[n["label"].casefold()].append(n["id"])
        links = {row["corpus_entity_id"]: row for row in self.s.rows("link_decisions.jsonl")}
        candidates = {row["candidate_id"]: row for row in self.s.rows("wikidata_candidates.jsonl")}
        facts = {row["corpus_entity_id"]: row for row in self.s.rows("entity_facts.jsonl")}
        for ce, n in sorted(self.nodes.items()):
            here = self.paths[ce]
            episodes = sorted({episode_of[m["passage_id"]] for m in n["mentions"]}, key=lambda e: self.codes[e])
            sources, cited = [], set()

            def cite(pid: str) -> str:
                if pid not in cited:
                    cited.add(pid)
                    sources.append({"id": pid, "resource": relative(here, self.paths[self.passages[pid]["episode_id"]]) + f"#{pid}",
                                    "title": self.passage_title(pid)})
                return f"[^{pid}]"

            identity = {"status": n["resolution_status"], "method": n["resolution_method"]}
            label = n["label"]
            description = (f"{n['type']} discussed in {len(episodes)} episode{'s' if len(episodes) != 1 else ''} of {self.site.title}"
                           f" ({len(n['mentions'])} mention{'s' if len(n['mentions']) != 1 else ''}).")
            body = [f"# {link_text(label)}", "", f"{n['type']} · identity {n['resolution_status']} ({n['resolution_method'].replace('_', ' ')})"
                    + (" · generic term" if n.get("generic") else ""), ""]
            aliases = sorted(set(n["aliases"]) - {label})
            if aliases:
                body += ["Also heard as: " + ", ".join(link_text(a) for a in aliases) + ".", ""]
            same_name = [other for other in by_label[label.casefold()] if other != ce]
            if same_name:
                body += ["Other entities with this name: " + ", ".join(
                    self.link(here, other, self.display[other])
                    for other in sorted(same_name)) + ".", ""]
            wikidata = None
            if n.get("qid"):
                qid = n["qid"]
                sources.append({"id": f"wikidata-{qid}", "resource": f"https://www.wikidata.org/wiki/{qid}", "title": f"Wikidata item {qid}"})
                wikidata = {"item": qid, "status": n["link_status"], "confidence": n.get("link_confidence")}
                body += [f"Wikidata: [{qid}](https://www.wikidata.org/wiki/{qid}), linked automatically"
                         + (f" (confidence {n['link_confidence']:.2f})" if n.get("link_confidence") is not None else "")
                         + ". The link says which item the system took the name to mean; it is not a statement of the podcast.", ""]
                life = (facts.get(ce) or {}).get("life") or {}
                if (span := lifespan(life)) is not None:
                    body += [f"{span}, according to Wikidata.[^wikidata-{qid}]", ""]
            elif n["link_status"] == "ambiguous" and ce in links:
                options = [candidates[c] for c in links[ce]["candidate_ids"] if c in candidates][:3]
                wikidata = {"status": "ambiguous", "candidates": [c["qid"] for c in options]}
                if options:
                    body += ["Wikidata: not decided between " + ", ".join(
                        f"[{c['qid']}](https://www.wikidata.org/wiki/{c['qid']}) ({link_text(c.get('label') or '')})" for c in options) + ".", ""]
            relations = []
            lines = []
            for direction, rows, other_key in (("outgoing", outgoing.get(ce, []), "target"), ("incoming", incoming.get(ce, []), "source")):
                grouped = defaultdict(list)
                for r in rows:
                    grouped[r["predicate"]].append(r)
                for pid_ in sorted(grouped):
                    p = self.s.registry.get(pid_)
                    wording = p.wording if direction == "outgoing" else p.inverse_wording
                    lines += [f"### {link_text(wording)}", "", f"({self.link(here, f'predicate:{p.id}', p.id)})", ""]
                    for r in sorted(grouped[pid_], key=lambda r: self.nodes[r[other_key]]["label"].casefold()):
                        pieces = [e for e in r["evidence"] if e["nli"] == "supported"]
                        ordered = sorted(pieces, key=lambda e: (bool(e.get("boilerplate")), -e["score"], e["passage_id"]))
                        evidence = list(dict.fromkeys(e["passage_id"] for e in ordered))
                        shown = evidence[:self.config.okf.evidence_per_relation]
                        more = len(evidence) - len(shown)
                        other = r[other_key]
                        lines.append(f"- {self.link(here, other, self.display[other])} "
                                     + " ".join(cite(pid) for pid in shown)
                                     + (f" and {more} more passage{'s' if more != 1 else ''}" if more else ""))
                        relations.append({"predicate": p.id, "direction": direction, "other": relative(here, self.paths[other]),
                                          "assertion": r["id"], "verdict": "supported", "evidence": evidence})
                    lines.append("")
            if lines:
                body += ["## What the podcast states", "",
                         "Statements found in the transcripts and supported by their passages (see "
                         + f"[reading this bundle]({relative(here, 'about/reading-this-bundle.md')})).", ""] + lines
            claimed = sorted(claims_of.get(ce, []), key=lambda c: (self.codes[c["episode_id"]], c["span"][0], c["id"]))
            if claimed:
                body += ["## Claims attributed here", "",
                         "Positions the podcast attributes, in the words of the sentence. The family and stance "
                         "are read from the sentence by rules; a necessary condition is never read as sufficient.", ""]
                for c in claimed[:self.config.okf.evidence_per_relation * 4]:
                    other = c["other"]["entity"] if c["other"] else None
                    with_ = f" with {self.link(here, other, self.display[other])}" if other in self.nodes else ""
                    body.append(f"- {c['stance'].replace('_', ' ')}{with_} ({c['family'].replace('_', ' ')}): "
                                f"\u201c{markdown_text(c['proposition']['text'])}\u201d {cite(c['passage_id'])}")
                body.append("")
            held_back = sorted(withheld.get(ce, []), key=lambda r: (r["predicate"], r["target"]))
            if held_back:
                body += ["## Found but withheld", "",
                         "Supported by the check model, then withheld by the checks after the merge (types, lifetimes, "
                         "what the sentence does). Kept for inspection; not a statement of the podcast.", ""]
                body += [f"- {link_text(self.s.registry.get(r['predicate']).wording)} "
                         f"{self.link(here, r['target'], self.display[r['target']])} ({', '.join(r['checks'])})"
                         for r in held_back[:self.config.okf.associations_per_entity] if r["target"] in self.nodes]
                body.append("")
            near = sorted(partners.get(ce, []))[:self.config.okf.associations_per_entity]
            if near:
                body += ["## Discussed together", "", "Named in the same passages. This says nothing about how they are related.", ""]
                body += [f"- {self.link(here, b, lab)} ({grade}, {count} shared passage{'s' if count != 1 else ''})"
                         for _, _, lab, b, grade, count in near] + [""]
            if episodes:
                body += ["## Episodes", ""] + [f"- {self.link(here, e, self.codes[e] + ': ' + self.titles[e])}" for e in episodes] + [""]
            used = set(FOOTNOTE_USE.findall("\n".join(body)))
            sources = [s for s in sources if s["id"] in used]
            if sources:
                body += [f"[^{s['id']}]: {link_text(s['title'])}" for s in sources]
            meta = {"type": n["type"], "title": label, "description": description, "tags": [n["type"]],
                    "generated": self.generated, "sources": sources,
                    f"{X}-id": ce, f"{X}-iri": f"{self.base}entity/{ce}", f"{X}-identity": identity,
                    f"{X}-aliases": aliases, f"{X}-wikidata": wikidata, f"{X}-relations": relations,
                    **({f"{X}-claims": [c["id"] for c in claimed],
                        f"{X}-withheld": [{"assertion": r["id"], "reasons": r["checks"]} for r in held_back]}
                       if "claims" in graph else {})}
            self.files[here] = front_matter(meta) + "\n".join(body) + "\n"

    def write_predicates(self) -> None:
        for p in self.s.registry.predicates:
            here = self.paths[f"predicate:{p.id}"]
            meta = {"type": "Predicate", "title": p.wording, "description": p.definition, "generated": self.generated,
                    f"{X}-id": p.id, f"{X}-iri": f"{self.base}vocabulary/{p.id}"}
            body = [f"# {link_text(p.wording)}", "", markdown_text(p.definition), "",
                    f"- Read backwards: {link_text(p.inverse_wording)}",
                    f"- Subject: {', '.join(p.subject_types)}; object: {', '.join(p.object_types)}",
                    f"- Kind of statement: {p.category}" + (f"; stance: {p.stance}" if p.stance else ""),
                    f"- Checked as: \u201c{link_text(p.verification.template)}\u201d"
                    + (" and the reverse must not hold" if p.verification.reverse_check else ""),
                    (f"- Proposed by the relation model with: {', '.join(link_text(w) for w in (p.extraction.prompt_label, *p.extraction.wordings))}"
                     if p.extraction is not None else "- Read from bounded claims of the discourse step, not proposed by the relation model")]
            if p.experimental:
                body.append("- Experimental: kept apart from the views")
            if p.external.wikidata_property:
                pid = p.external.wikidata_property
                body.append(f"- Closest Wikidata property: [{pid}](https://www.wikidata.org/wiki/Property:{pid})"
                            + (" (stated on the object)" if p.external.direction == "inverse" else ""))
            self.files[here] = front_matter(meta) + "\n".join(body) + "\n"

    def write_about(self) -> None:
        here = "about/reading-this-bundle.md"
        meta = {"type": "Guide", "title": "Reading this bundle",
                "description": "What the statements, the associations, the identity statuses and the external facts in this bundle mean.",
                "generated": self.generated}
        body = ["# Reading this bundle", "",
                "**What the podcast states.** A statement was proposed by a relation model in a transcript passage and checked "
                "by a language inference model against that passage. Only statements the passages support are listed; each cites "
                "its passages in footnotes. A statement says what the podcast reports, in the narrator's account, not that it is "
                "a historical fact.", "",
                "**Discussed together.** Two entities named in the same passages, graded by how close the names are (close, "
                "adjacent, repeated, unknown). This is co-occurrence, not a statement about how the two are related.", "",
                "**Identity.** An entity is one referent the mentions were resolved to. *provisional* means resolved by rules "
                "or models and not reviewed; *unresolved* means the rules abstained; *reviewed* means a person decided. Two "
                "entities can share a name; each page lists the others.", "",
                "**Wikidata.** A link to a Wikidata item says which item the name was taken to mean. Lifespans come from that "
                "item and are attributed to it.", "",
                "**Completeness.** Statements the check did not support (abstained or contradicted) are not in this bundle; the "
                "RDF export of the same build holds them with their scores."]
        self.files[here] = front_matter(meta) + "\n".join(body) + "\n"

    def write_indexes(self) -> None:
        """index.md in every folder (SPEC 8), and the bundle metadata in the root one (8.1)."""
        label_of = {self.paths[ce]: self.display[ce] for ce in self.nodes}
        folders = defaultdict(list)
        for path, text in self.files.items():
            folders[str(PurePosixPath(path).parent)].append((path, text))
        for folder, entries in folders.items():
            lines = [f"# {folder.split('/')[-1].replace('-', ' ').capitalize()}", ""]
            for path, text in sorted(entries, key=lambda e: (label_of.get(e[0]) or title_of(e[1])).casefold()):
                label = label_of.get(path) or title_of(text)
                lines.append(f"* [{link_text(label)}]({relative(f'{folder}/index.md', path)}) - {link_text(description_of(text))}")
            self.files[f"{folder}/index.md"] = "\n".join(lines) + "\n"
        tops = sorted({path.split("/")[0] for path in self.files if "/" in path})
        sub = defaultdict(set)
        for path in self.files:
            parts = path.split("/")
            if len(parts) > 2:
                sub[parts[0]].add(parts[1])
        for top, children in sub.items():
            if f"{top}/index.md" not in self.files:
                self.files[f"{top}/index.md"] = "\n".join(
                    [f"# {top.capitalize()}", ""] + [f"* [{c}]({c}/index.md)" for c in sorted(children)]) + "\n"
        root = {"okf_version": OKF_VERSION, "title": self.config.okf.title or self.site.title,
                "description": self.config.okf.description, "license": self.config.okf.license,
                f"{X}-build": self.s.manifest["build_id"], f"{X}-base-iri": self.base}
        counts = defaultdict(int)
        for path in self.files:
            if not path.endswith("/index.md"):
                counts[path.split("/")[0]] += 1
        body = [f"# {link_text(root['title'])}", "", markdown_text(self.config.okf.description), "",
                f"* [Reading this bundle](about/reading-this-bundle.md) - what the statements, associations and statuses mean"]
        body += [f"* [{top.capitalize()}]({top}/index.md) - {counts[top]} {'file' if counts[top] == 1 else 'files'}"
                 for top in tops if top != "about"]
        self.files["index.md"] = front_matter(root) + "\n".join(body) + "\n"
        day = self.s.manifest["started_utc"][:10]
        self.files["log.md"] = (f"# Log\n\n## {day}\n\n**Creation** Exported from build {self.s.manifest['build_id']} "
                                f"(graph.json {self.s.manifest['artifact_sha256']['graph.json'][:12]}).\n")


def year(value: int) -> str:
    return f"{-value} BCE" if value < 0 else str(value)


def lifespan(life: dict) -> str | None:
    """"Lived 427 BCE to 347 BCE", "Born 1926", "Died 1650" or "Active ...", "about" when approximate."""
    start, end = life.get("start"), life.get("end")
    if start is None and end is None:
        return None
    about = "about " if life.get("approximate") else ""
    if life.get("basis") == "floruit":
        return f"Active {about}{' to '.join(year(v) for v in (start, end) if v is not None)}"
    if start is not None and end is not None:
        return f"Lived {about}{year(start)} to {year(end)}"
    if start is not None:
        return f"Born {about}{year(start)}" + (", living" if life.get("living") else "")
    return f"Died {about}{year(end)}"


def title_of(text: str) -> str:
    match = re.search(r'(?m)^title: (".*")$', text)
    return json.loads(match.group(1)) if match else "Untitled"


def description_of(text: str) -> str:
    match = re.search(r'(?m)^description: (".*")$', text)
    return json.loads(match.group(1)) if match else ""


# -- conformance -------------------------------------------------------------------------------

def check_bundle(out: Path) -> dict:
    """The conformance rules of SPEC 11.1 and the warnings of the reference validator this
    producer can avoid: every front matter is a YAML mapping, reserved files follow 8 and 9, every
    concept has a type, every link inside the bundle resolves, every footnote names a source."""
    import yaml

    problems, concepts, links, broken = [], defaultdict(int), 0, []
    files = sorted(out.rglob("*.md"))
    for path in files:
        rel = path.relative_to(out).as_posix()
        text = path.read_text(encoding="utf-8")
        meta = {}
        if text.startswith("---\n"):
            end = text.find("\n---\n", 4)
            if end < 0:
                problems.append(f"{rel}: front matter not closed")
                continue
            meta = yaml.safe_load(text[4:end])
            if not isinstance(meta, dict):
                problems.append(f"{rel}: front matter is not a mapping")
                continue
        name = path.name
        if name == "index.md" and rel != "index.md" and meta:
            problems.append(f"{rel}: an index below the root has front matter")
        if name == "log.md":
            if meta:
                problems.append(f"{rel}: log.md has front matter")
            for heading in re.findall(r"(?m)^## (.+)$", text):
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", heading.strip()):
                    problems.append(f"{rel}: log heading {heading!r} is not YYYY-MM-DD")
        if name not in ("index.md", "log.md"):
            if not meta.get("type"):
                problems.append(f"{rel}: no type, so not a concept")
            else:
                concepts[meta["type"]] += 1
            ids = {s["id"] for s in meta.get("sources") or [] if "id" in s}
            for label in set(FOOTNOTE_USE.findall(text)):
                if label not in ids:
                    problems.append(f"{rel}: footnote {label} names no source")
        for target in LINK.findall(text):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
                continue
            links += 1
            from urllib.parse import unquote
            file_part = unquote(target.split("#", 1)[0])
            resolved = (out / file_part.lstrip("/")) if file_part.startswith("/") else (path.parent / file_part)
            if file_part and not resolved.resolve().is_file():
                broken.append(f"{rel} -> {target}")
    root = yaml.safe_load((out / "index.md").read_text().split("\n---\n", 1)[0][4:])
    if root.get("okf_version") != OKF_VERSION:
        problems.append("index.md: okf_version missing")
    return {"okf_version": OKF_VERSION, "files": len(files), "concepts": dict(sorted(concepts.items())),
            "internal_links": links, "broken_links": len(broken), "broken_sample": broken[:5],
            "problems": len(problems), "problem_sample": problems[:5], "conformant": not problems,
            "bytes": sum(p.stat().st_size for p in out.rglob("*") if p.is_file())}


def write_bundle(source, config, writer, out: Path) -> dict:
    out.mkdir(parents=True)
    return Bundle(source, config, writer).write(out)
