"""What a sentence does with a relation it seems to state (master plan 4.3).

GLiREL proposes a relation and NLI checks one hypothesis against the passage. Both read
"Augustine wrote the way Miles Davis played trumpet" as influence: the hypothesis is entailed by
the words, but the sentence draws an analogy. This step reads the focal sentence of every relation
candidate with a dependency parse (spaCy's ``en_core_web_sm``, already used for terms and roles)
and records what the sentence does with its two ends, as one of the functions of
``discourse_models.Function``:

  hypothetical_example   an end inside "imagine ...", "suppose ..." (said to the listener)
  analogy                an end inside "the way X did", "just as", "as if"
  rhetorical_comparison  an end inside "like X", "unlike X", "than X", "similar to X"
  enumeration            the two ends are items of one list ("Plato, Aristotle and Plotinus")
  objection              under "one might object", "an objection"
  reported_disagreement  under "disagree", "dispute", "debate"
  negation               "not", "never", "no" between the two ends
  quotation              an end inside quotation marks or "quote ... unquote"
  narrator_interpretation  under "I think", "we might say", "arguably"
  philosophical_attribution  one end says, argues or thinks something about the other
  historical_assertion   none of these: the narrator states it

The first one that applies wins, in that order. Each comes with the words it rests on (cues), so a
reader can see why. Three more things are recorded because the identity checks need them
(assertion_checks.py): an end that is a title or name rather than a referent ("honoured with the
title the Second Master"), an end whose concept is someone else's ("Plotinus' universal intellect"),
and two ends that one coreference cluster joins (one referent named twice).

**Competing hypotheses.** A comparison cue can belong to another part of the sentence. For an
NLI-supported candidate with an analogy or comparison reading, a second hypothesis is checked: that
the two are only compared ("Augustine is compared with Miles Davis."). Entailed, the reading
stands; not entailed, the cue is set aside and the next reading applies. The relation is never
judged by one positive hypothesis alone, and no score is treated as a probability.

The words are settings (``config/discourse.en-v1.json``), as they belong to one language. A
transcript in another language, or without sentences, gets no readings and its relations keep
the plain historical reading; the step says so instead of guessing.
"""

from __future__ import annotations

from collections import defaultdict

from spoken_record.discourse_models import (FUNCTIONS, CompetingCheck, Cue, DiscourseConfig, RelationReading,
                                            Span)

QUOTE_MARKS = '"“”'


def load_parser(config: DiscourseConfig):
    """The pinned spaCy model, without its entity recogniser (the mentions come from GLiNER)."""
    import spacy
    nlp = spacy.load(config.parser, disable=["ner"])
    if nlp.meta.get("version") != config.parser_version:
        raise ValueError(f"{config.parser} {nlp.meta.get('version')} is installed, the settings pin {config.parser_version}")
    return nlp


class Parsed:
    """One parsed sentence, with offsets in the transcript."""

    def __init__(self, sentence, doc, text: str):
        self.sentence, self.doc, self.offset, self.text = sentence, doc, sentence.char_start, text

    def start(self, token) -> int:
        return self.offset + token.idx

    def end(self, token) -> int:
        return self.offset + token.idx + len(token.text)

    def tokens_in(self, start: int, end: int) -> list:
        return [t for t in self.doc if not t.is_space and self.start(t) < end and self.end(t) > start]

    def root_of(self, start: int, end: int):
        """The token of a character range whose head lies outside it: the head word of the phrase."""
        tokens = self.tokens_in(start, end)
        if not tokens:
            return None
        inside = {t.i for t in tokens}
        heads = [t for t in tokens if t.head.i not in inside or t.head.i == t.i]
        return heads[0] if heads else tokens[-1]

    def span(self, tokens) -> Span:
        tokens = [t for t in tokens if not t.is_space and not t.is_punct] or list(tokens)
        start, end = min(self.start(t) for t in tokens), max(self.end(t) for t in tokens)
        return Span(text=self.text[start:end], char_start=start, char_end=end)

    def cue(self, kind, tokens, endpoint=None) -> Cue:
        span = self.span(tokens if isinstance(tokens, list) else [tokens])
        return Cue(kind=kind, text=span.text, char_start=span.char_start, char_end=span.char_end, endpoint=endpoint)


def parse_sentences(nlp, text: str, sentences, batch_size: int = 256) -> dict[str, Parsed]:
    """Every sentence parsed on its own, so a parse never reaches across a sentence boundary."""
    docs = nlp.pipe((text[s.char_start:s.char_end] for s in sentences), batch_size=batch_size)
    return {s.sentence_id: Parsed(s, doc, text) for s, doc in zip(sentences, docs, strict=True)}


def lemma(token) -> str:
    return token.lemma_.lower()


def climb(token):
    """The token and its heads up to the root of the sentence."""
    yield token
    yield from token.ancestors


def common_ancestor(a, b):
    """The lowest token that both are under (one of them, if one is under the other), or None when
    the parser gave the sentence two roots and they are under different ones."""
    above = {t.i for t in climb(a)}
    return next((t for t in climb(b) if t.i in above), None)


def phrase(tokens) -> str:
    return " ".join(t.lower_ for t in tokens)


# ---------------------------------------------------------------------------------------------
# Cues about one end


def counterpart(word):
    """What a comparison attached to ``word`` sets its end beside: the subject of the clause
    ("Like the Stoics, Cicero wrote about duty": Cicero), or the noun or pronoun it is attached to.
    None when the parse shows neither."""
    for w in climb(word):
        if w.pos_ in ("NOUN", "PROPN", "PRON"):
            return w
        if w.pos_ in ("VERB", "AUX"):
            subject = subject_of(w)
            if subject is not None:
                return subject
            if w.dep_ not in ("conj", "xcomp", "advcl", "ccomp"):
                return None
    return None


def compared_with(top, other, lex) -> bool:
    """Whether the comparison ``top`` sets its end beside the other end. "Like the Stoics, Cicero
    wrote about duty" compares the Stoics with Cicero, and says of the Stoics too that they wrote
    about duty: between the Stoics and duty the sentence states what it states. Only a comparison
    of likeness (``shared_view_prepositions``) says the same of both; "unlike", "than" or "similar
    to" set their end apart from everything else in the clause. When the parse shows no
    counterpart, the comparison is taken to concern the other end."""
    if top.lower_ not in lex.shared_view_prepositions:
        return True
    side = counterpart(top.head)
    if side is None:
        return True
    inside = {t.i for t in top.subtree}
    if other.i in {t.i for t in side.subtree if t.i not in inside}:
        return True
    # What is said of both is the clause the comparison is attached to, without a clause joined to
    # it ("Like X, Y pitied the fool, and argued that ..." says nothing of X about the argument).
    verb = next((w for w in climb(top.head) if w.pos_ in ("VERB", "AUX")), None)
    if verb is None:
        return True
    return other.i in {t.i for c in verb.children if c.dep_ == "conj" for t in c.subtree}


def comparison_cue(parsed: Parsed, token, lex, endpoint):
    """An end inside "like X", "than X", "similar to X" (comparison) or "the way X did", "just as"
    (analogy). Returns the cue and the word whose phrase the comparison is, or (None, None)."""
    doc = parsed.doc
    for a in climb(token):
        if a.dep_ == "pobj":
            p = a.head
            # "something like grief", "a work like the City of God": "like" on a noun gives an example.
            if p.lower_ in lex.shared_view_prepositions and p.head.pos_ in ("NOUN", "PRON", "PROPN"):
                continue
            if p.lower_ in lex.comparison_prepositions:
                return parsed.cue("comparison", [p, *a.subtree], endpoint), p
            if p.lower_ in ("to", "with") and lemma(p.head) in lex.comparison_heads:
                return parsed.cue("comparison", [p.head, p], endpoint), p
        # "Augustine wrote the way Miles Davis played": "the way" says how a verb was done. As the
        # object of a preposition ("rooted in the way X argues") it is only a topic.
        if a.dep_ == "relcl" and lemma(a.head) in lex.analogy_nouns and a.head.dep_ in ("dobj", "npadvmod", "advmod"):
            return parsed.cue("analogy", [*[c for c in a.head.children if c.dep_ == "det"], a.head], endpoint), a.head
        if a.dep_ == "advcl":
            for m in (c for c in a.children if c.dep_ == "mark"):
                before = phrase(doc[m.i - 1:m.i + 1]) if m.i > 0 else ""
                after = phrase(doc[m.i:m.i + 2])
                if before in lex.analogy_marks or after in lex.analogy_marks:
                    words = doc[m.i - 1:m.i + 1] if before in lex.analogy_marks else doc[m.i:m.i + 2]
                    return parsed.cue("analogy", list(words), endpoint), a
    return None, None


def holder_of(token):
    """Who a name is given to, at the first verb above ``token``: the subject of a passive ("he was
    honoured with the title"); else the object of an active naming ("they called him the
    Commentator", "refers to the creation as an emanation", "the element which he calls the will":
    the element); else the subject, or the noun a participle like "known" or "named" describes.
    Whoever gives the name is not its holder ("what Aristotle called epicheia")."""
    for t in climb(token):
        if t.pos_ in ("VERB", "AUX"):
            passive = next((c for c in t.children if c.dep_ == "nsubjpass"), None)
            if passive is not None:
                return passive
            named = next((c for c in t.children if c.dep_ == "dobj" and c.i != token.i), None) or next(
                (g for c in t.children if c.dep_ == "prep" and c.lower_ == "to" for g in c.children if g.dep_ == "pobj"), None)
            if named is not None:
                return t.head if named.tag_ in ("WDT", "WP") and t.dep_ == "relcl" else named
            found = subject_of(t)
            if found is None and t.dep_ in ("acl", "relcl") and t.head.pos_ in ("NOUN", "PROPN", "PRON"):
                return t.head
            return found
    return None


def designation_cue(parsed: Parsed, token, lex, endpoint):
    """An end that is a title or a name, and whom it names: "he was honoured with the title the
    Second Master" (he), "they called him the Commentator" (him), "known as the Angelic Doctor",
    "the so-called X". Returns the cue and the token it names, or (None, None)."""
    head = token.head
    words = None
    if token.dep_ == "appos" and lemma(head) in lex.designation_nouns:
        words = [head]
    elif token.dep_ == "pobj" and head.lower_ == "of" and lemma(head.head) in lex.designation_nouns:
        # "the name of X", "a man by the name of X": X is the name of whoever the phrase is about,
        # which the phrase itself says; it names nobody else in the sentence.
        return parsed.cue("designation", [head.head, head], endpoint), None
    elif token.dep_ in ("oprd", "attr", "xcomp") and lemma(head) in lex.designation_verbs:
        words = [head]
    elif token.dep_ == "pobj" and head.lower_ == "as" and lemma(head.head) in lex.designation_as_verbs:
        words = [head.head, head]
    named = [c for c in token.children if c.lower_ == "so-called"]
    if words is None and named:
        return parsed.cue("designation", named, endpoint), None
    if words is None:
        return None, None
    return parsed.cue("designation", words, endpoint), holder_of(words[0])


def governs(subject, token) -> bool:
    """``subject`` is the subject or the owner of a word that ``token`` is said under: "Gaunilo
    argued that Anselm's proof failed", "al-Tusi's position, which equated existence with
    essence", "his rejection of Avicenna's distinction"."""
    return subject.dep_ in ("nsubj", "nsubjpass", "poss") and subject.head.i in {t.i for t in token.ancestors}


def possessor_of(token):
    """The possessor of an end ("Plotinus' universal intellect"), if it has one."""
    return next((c for c in token.children if c.dep_ == "poss"), None)


def quotation_cue(parsed: Parsed, start: int, endpoint, lex):
    text = parsed.text[parsed.offset:start]
    if sum(text.count(mark) for mark in QUOTE_MARKS) % 2 == 1:
        return Cue(kind="quotation", text="“", char_start=start, char_end=start + 1, endpoint=endpoint)
    before = [t for t in parsed.doc if parsed.end(t) <= start and t.lower_ in lex.quotation_words]
    if before:
        return parsed.cue("quotation", before[-1:], endpoint)
    return None


def hypothetical_cue(parsed: Parsed, token, lex, endpoint):
    """An end under an "imagine" or "suppose" said to the listener, or under an "if" in a sentence
    that offers an example."""
    sentence_words = " ".join(t.lower_ for t in parsed.doc)
    for a in climb(token):
        if a.pos_ == "VERB" and lemma(a) in lex.hypothetical_verbs:
            subjects = [c for c in a.children if c.dep_ in ("nsubj", "nsubjpass")]
            # Said to the listener ("imagine", "suppose you"), not the speaker's hedge ("I suppose").
            if not subjects or subjects[0].lower_ in lex.generic_subjects:
                return parsed.cue("hypothetical", [a], endpoint)
        if a.dep_ == "advcl" and any(c.dep_ == "mark" and c.lower_ == "if" for c in a.children) \
                and any(f" {cue} " in f" {sentence_words} " for cue in lex.hypothetical_cues):
            return parsed.cue("hypothetical", [c for c in a.children if c.dep_ == "mark"], endpoint)
    return None


# ---------------------------------------------------------------------------------------------
# Cues about the pair


def coordination_head(token):
    while token.dep_ == "conj" and token.head is not token:
        token = token.head
    return token


def enumeration_cue(parsed: Parsed, a, b, lex):
    """The two ends are items of one list, and the list is not the subject of a verb that needs two
    ("Plato and Aristotle disagreed")."""
    head = coordination_head(a)
    if head.i != coordination_head(b).i or a.i == b.i:
        return None
    if lemma(head.head) in lex.reciprocal_verbs:
        return None
    conjunctions = [t for t in head.subtree if t.dep_ == "cc" and coordination_head(t.head).i == head.i]
    return parsed.cue("enumeration", conjunctions or [head])


def view_verb(end, lex):
    """The verb whose subject ``end`` is, alone, in a list ("Aquinas and Henry propose") or through a
    likeness ("Like Plato, Blund argues", "the Fathers, like Origen, held"); None otherwise."""
    t = coordination_head(end)
    if t.dep_ == "pobj" and t.head.lower_ in lex.shared_view_prepositions:
        t = t.head.head
        if t.pos_ in ("VERB", "AUX"):
            return t
        t = coordination_head(t)
    return t.head if t.dep_ in ("nsubj", "nsubjpass") else None


def shared_view(a, b, lex) -> bool:
    """Both ends say one thing: they are subjects of one verb of holding a view that says what
    ("Like Plato, Blund argues that being alive is intrinsic to soul"). Not a verb of disputing,
    and not a likeness of what they did ("Like the Stoics, Cicero wrote about duty")."""
    verb, other = view_verb(a, lex), view_verb(b, lex)
    return verb is not None and other is not None and verb.i == other.i and a.i != b.i \
        and lemma(verb) in lex.reporting_verbs and lemma(verb) not in lex.disagreement_words \
        and any(c.dep_ == "ccomp" for c in verb.children)


def path(token, top):
    """The tokens from ``token`` up to ``top``, both included."""
    out = []
    for t in climb(token):
        out.append(t)
        if t.i == top.i:
            break
    return out


ARGUMENTS = ("nsubj", "nsubjpass", "dobj", "attr", "pobj", "agent", "dative", "oprd")


def argument_of(token, verb) -> bool:
    """Whether ``token`` fills a place of ``verb``: its subject or object, also through a list
    ("X or Y") or a preposition ("influenced by X")."""
    t = coordination_head(token)
    if t.head.i == verb.i and t.dep_ in ARGUMENTS:
        return True
    return t.dep_ == "pobj" and t.head.dep_ in ("prep", "agent") and t.head.head.i == verb.i


CLAUSES = ("advcl", "ccomp", "relcl", "acl", "parataxis", "csubj")


def boundary(token) -> bool:
    """A word that starts a clause of its own: a subordinate clause, or a verb joined with "and"."""
    return token.dep_ in CLAUSES or (token.dep_ == "conj" and token.pos_ in ("VERB", "AUX"))


def reaches(end, word) -> bool:
    """Whether what is said with ``word`` concerns ``end``: the end is in the clause of the word,
    or the word is in a relative clause on the end ("Ockham, who never read Aristotle")."""
    if word.i in {t.i for t in climb(end)}:
        return not any(boundary(t) for t in path(end, word)[:-1])
    clause = next((t for t in climb(word) if boundary(t)), None)
    return clause is not None and clause.dep_ in ("relcl", "acl") and clause.head.i == coordination_head(end).i


def negation_cue(parsed: Parsed, a, b, lca, lex):
    """A "not", "never" or "no" on a word one of the two ends is an argument of, when that word
    concerns both ends ("Though he criticizes X, Y does not go as far" denies nothing of X). "Not
    just" and "not only" add rather than deny."""
    doc = parsed.doc
    for t in {t.i: t for t in path(a, lca) + path(b, lca)}.values():
        if not (argument_of(a, t) or argument_of(b, t) or (t.i in (a.i, b.i))):
            continue
        if not (reaches(a, t) and reaches(b, t)):
            continue
        for c in t.children:
            if not (c.dep_ == "neg" or (c.dep_ in ("det", "advmod") and c.lower_ in lex.negative_determiners)):
                continue
            following = doc[c.i + 1].lower_ if c.i + 1 < len(doc) else ""
            if following in ("just", "only", "merely", "simply"):
                continue
            return parsed.cue("negation", [c])
    return None


def dominating(lca):
    """The tokens a relation between two ends is said under: their lowest common ancestor and its heads."""
    return list(climb(lca))


def subject_of(token):
    return next((c for c in token.children if c.dep_ in ("nsubj", "nsubjpass")), None)


def objection_cue(parsed: Parsed, lca, lex):
    """An objection the two ends are said under. A pair inside what an objection is against
    ("objections to Avicenna's distinction") is presupposed by it, not raised as one."""
    for t in dominating(lca):
        if lemma(t) in lex.objection_words:
            target = next((c for c in t.children if c.dep_ == "prep" and c.lower_ in lex.target_prepositions), None)
            if target is not None and lca.i in {x.i for x in target.subtree}:
                return None
            return parsed.cue("objection", [t])
        subject = subject_of(t)
        if t.pos_ == "VERB" and lemma(t) in lex.reporting_verbs and subject is not None \
                and subject.lower_ in lex.generic_subjects \
                and any(c.dep_ == "aux" and c.lower_ in lex.modals for c in t.children):
            return parsed.cue("objection", [subject, t])
    return None


def parties(word, lex) -> list:
    """Who a disagreement word sets against each other: its subject and object, the objects of its
    prepositions of parties ("with", "between"), and each item of a coordination on its own."""
    found = [c for c in word.children if c.dep_ in ("nsubj", "nsubjpass", "dobj", "poss", "agent")]
    found += [g for c in word.children if c.dep_ == "prep" and c.lower_ in lex.party_prepositions
              for g in c.children if g.dep_ == "pobj"]
    return [x for f in found for x in (f, *f.conjuncts)]


def party_of(token, sides) -> int | None:
    """The side an end belongs to: the nearest party above it (or itself)."""
    ids = {t.i for t in sides}
    return next((t.i for t in climb(token) if t.i in ids), None)


def disagreement_cue(parsed: Parsed, a, b, lca, lex):
    """A disagreement reported between the two ends: they are on different sides of it ("Scotus
    debated with a follower of Aquinas" sets Scotus against the follower, not the follower against
    Aquinas)."""
    for t in dominating(lca):
        if lemma(t) in lex.disagreement_words:
            sides = parties(t, lex)
            one, two = party_of(a, sides), party_of(b, sides)
            if one is not None and two is not None and one != two:
                return parsed.cue("disagreement", [t])
            return None
    return None


def narrator_cue(parsed: Parsed, lca, lex):
    for t in dominating(lca):
        subject = subject_of(t)
        if t.pos_ in ("VERB", "AUX") and lemma(t) in lex.reporting_verbs and subject is not None \
                and subject.lower_ in lex.narrator_subjects:
            return parsed.cue("narrator", [subject, t])
    words = " ".join(t.lower_ for t in parsed.doc)
    for item in lex.narrator_phrases:
        if f" {item} " in f" {words} ":
            first = item.split()[0]
            token = next((t for t in parsed.doc if t.lower_ == first), None)
            if token is not None:
                return parsed.cue("narrator", list(parsed.doc[token.i:token.i + len(item.split())]))
    return None


class Frame:
    """An attribution: someone (``source``) says, thinks or holds what a clause says."""

    def __init__(self, source, verb, clause, negated: bool, form: str):
        self.source, self.verb, self.clause, self.negated, self.form = source, verb, clause, negated, form


def frames(parsed: Parsed, lex) -> list[Frame]:
    """Reporting frames of a sentence: "X thinks that P", "X goes so far as to say that P",
    "according to X, P". The subject is looked for on the verb, then on the verbs it depends on."""
    out = []
    for verb in parsed.doc:
        if verb.pos_ not in ("VERB", "AUX") or lemma(verb) not in lex.reporting_verbs:
            continue
        holder, source = verb, subject_of(verb)
        while source is None and holder.dep_ in ("advcl", "xcomp", "advmod", "acomp", "conj") and holder.head is not holder:
            holder = holder.head
            source = subject_of(holder)
        if source is None:
            continue
        clauses = [c for h in {verb.i: verb, holder.i: holder}.values() for c in h.children
                   if c.i > verb.i and (c.dep_ == "ccomp" or (c.dep_ == "advcl" and any(
                       m.dep_ == "mark" and m.lower_ == "that" for m in c.children)))]
        negated = any(c.dep_ == "neg" for c in verb.children) or any(c.dep_ == "neg" for c in holder.children)
        for clause in clauses:
            out.append(Frame(source, verb, clause, negated, "reporting"))
    for token in parsed.doc:
        if token.lower_ == "according":
            to = next((c for c in token.children if c.lower_ == "to"), None)
            source = next((c for c in to.children if c.dep_ == "pobj"), None) if to is not None else None
            if source is not None and token.head is not token:
                out.append(Frame(source, token, token.head, False, "according_to"))
    return out


def inside(token, top) -> bool:
    return any(t.i == top.i for t in climb(token))


def attribution_cue(parsed: Parsed, a, b, lex, found_frames):
    """One end is the one who says it and the other end is in what is said."""
    for frame in found_frames:
        for speaker, said in ((a, b), (b, a)):
            if inside(speaker, frame.source) and inside(said, frame.clause) and not inside(speaker, frame.clause):
                if frame.source.lower_ in lex.narrator_subjects:
                    continue
                return parsed.cue("attribution", [frame.verb]), frame
    return None, None


def qualification_cues(parsed: Parsed, tokens, lex) -> list[Span]:
    """Hedges and quantifiers on the given tokens ("basically", "some emotions", "may")."""
    found = []
    for t in tokens:
        for c in t.children:
            if (c.dep_ == "advmod" and c.lower_ in lex.hedges) or (c.dep_ == "det" and c.lower_ in lex.quantifiers) \
                    or (c.dep_ == "aux" and c.lower_ in lex.modals):
                found.append(parsed.span([c]))
    return sorted({(s.char_start, s.char_end): s for s in found}.values(), key=lambda s: s.char_start)


# ---------------------------------------------------------------------------------------------
# Readings of relation candidates


ORDER = {name: rank for rank, name in enumerate(FUNCTIONS)}
CUE_FUNCTION = {"hypothetical": "hypothetical_example", "analogy": "analogy", "comparison": "rhetorical_comparison",
                "enumeration": "enumeration", "objection": "objection", "disagreement": "reported_disagreement",
                "negation": "negation", "quotation": "quotation", "narrator": "narrator_interpretation",
                "attribution": "philosophical_attribution"}


def function_of(cues: list[Cue], ignore: set[str] = frozenset()) -> str:
    """The reading the cues give: the first function of discourse_models.FUNCTIONS that one cue gives."""
    found = [CUE_FUNCTION[c.kind] for c in cues if c.kind in CUE_FUNCTION and c.kind not in ignore]
    return min(found, key=ORDER.__getitem__) if found else "historical_assertion"


def cluster_index(clusters: list[list[list[int]]]):
    """Cluster number of every span of the coreference clusters."""
    spans = defaultdict(set)
    for number, cluster in enumerate(clusters):
        for start, end in cluster:
            spans[(start, end)].add(number)
    return spans


def clusters_of(index, start: int, end: int, parsed=None) -> set[int]:
    """Clusters with a span that is the range: one that lies inside it, or one that contains it and
    has the same head word in the parsed sentence. A longer phrase that only contains the range
    ("Peter Damian's letter on divine omnipotence" for "Peter Damian") is something else."""
    head = parsed.root_of(start, end) if parsed is not None else None
    found = set()
    for (s, e), numbers in index.items():
        if start <= s and e <= end:
            found |= numbers
        elif s <= start and end <= e:
            if parsed is None:
                found |= numbers
            elif parsed.offset <= s and e <= parsed.offset + len(parsed.doc.text):
                around = parsed.root_of(s, e)
                if around is not None and head is not None and around.i == head.i:
                    found |= numbers
    return found


def sentence_at(sentences, position: int):
    import bisect
    starts = [s.char_start for s in sentences]
    i = bisect.bisect_right(starts, position) - 1
    return sentences[i] if i >= 0 and sentences[i].char_start <= position < sentences[i].char_end else None


def read_candidate(run_id, candidate, parsed: Parsed | None, mention_spans, cluster_spans, config: DiscourseConfig):
    """The reading of one candidate's focal sentence. ``mention_spans`` maps the start of every
    mention and pronoun link of the episode to its end and entity, to tell a possessor that is
    someone else."""
    lex = config.lexicon
    empty = RelationReading(created_by_run_id=run_id, candidate_id=candidate.candidate_id, episode_id=candidate.episode_id,
                            sentence_id=parsed.sentence.sentence_id if parsed else None, function="historical_assertion",
                            cues=[], designation=[], same_cluster=False)
    if parsed is None:
        return empty
    head = parsed.root_of(candidate.head_char_start, candidate.head_char_end)
    tail = parsed.root_of(candidate.tail_char_start, candidate.tail_char_end)
    if head is None or tail is None:
        return empty
    cues, designation = [], []
    for token, side, start in ((head, "head", candidate.head_char_start), (tail, "tail", candidate.tail_char_start)):
        other = tail if side == "head" else head
        compared, top = comparison_cue(parsed, token, lex, side)
        # Both ends inside one comparison ("like Plotinus' universal intellect", "just as the Byzantines
        # resented Charlemagne"): the phrase still says what it says about the two; only an end
        # compared with the other is set apart.
        if compared is not None and other.i not in {t.i for t in top.subtree} and compared_with(top, other, lex):
            cues.append(compared)
        for found in (hypothetical_cue(parsed, token, lex, side), quotation_cue(parsed, start, side, lex)):
            if found is not None:
                cues.append(found)
        named, holder = designation_cue(parsed, token, lex, side)
        if named is not None:
            cues.append(named)
            other = tail if side == "head" else head
            other_range = (candidate.tail_char_start, candidate.tail_char_end) if side == "head" \
                else (candidate.head_char_start, candidate.head_char_end)
            # A title of the other end, or of someone one cluster joins with it: one referent twice.
            if holder is not None and (holder.i == other.i or bool(
                    clusters_of(cluster_spans, parsed.start(holder), parsed.end(holder), parsed)
                    & clusters_of(cluster_spans, *other_range, parsed))):
                designation.append(side)
        owner = possessor_of(token)
        if owner is not None:
            other_start, other_end = (candidate.tail_char_start, candidate.tail_char_end) if side == "head" \
                else (candidate.head_char_start, candidate.head_char_end)
            owner_start, owner_end = parsed.start(owner), parsed.end(owner)
            # Someone else's: the possessor is a name or pronoun of the episode that is not the other end.
            # When the other end is the subject of a verb the idea is said under ("Gaunilo argued that
            # Anselm's argument did not work"), the sentence states the other end's view of it.
            if not (other_start <= owner_start and owner_end <= other_end) and any(
                    s <= owner_start and owner_end <= e for s, e in mention_spans) and not governs(other, token):
                cues.append(parsed.cue("possessor", [owner], side))
    lca = common_ancestor(head, tail)
    found_frames = frames(parsed, lex)
    attribution, frame = attribution_cue(parsed, head, tail, lex, found_frames)
    pair = (enumeration_cue(parsed, head, tail, lex), negation_cue(parsed, head, tail, lca, lex),
            objection_cue(parsed, lca, lex), disagreement_cue(parsed, head, tail, lca, lex),
            narrator_cue(parsed, lca, lex)) if lca is not None else ()
    for found in (*pair, attribution):
        if found is not None:
            cues.append(found)
    qualifications = qualification_cues(parsed, [*([lca] if lca is not None else []), *([frame.verb] if frame else [])], lex)
    same = bool(clusters_of(cluster_spans, candidate.head_char_start, candidate.head_char_end, parsed)
                & clusters_of(cluster_spans, candidate.tail_char_start, candidate.tail_char_end, parsed))
    cues.sort(key=lambda c: (c.char_start, c.kind))
    return empty.model_copy(update={"function": function_of(cues), "cues": cues, "designation": sorted(designation),
                                    "same_cluster": same, "shared_view": shared_view(head, tail, lex),
                                    "qualifications": qualifications,
                                    "attribution": parsed.span([frame.verb]) if frame else None})


def confirm_comparisons(readings, evidence, verifier, config: DiscourseConfig, max_tokens: int):
    """The second hypothesis for NLI-supported candidates read as an analogy or comparison."""
    by_candidate = {row.candidate_id: row for row in evidence}
    out = []
    for reading in readings:
        check = by_candidate.get(reading.candidate_id)
        if reading.function not in ("analogy", "rhetorical_comparison") or check is None \
                or check.decision != "supported" or not check.subject_text or not check.object_text:
            out.append(reading)
            continue
        hypothesis = config.competing.template.format(subject=check.subject_text, object=check.object_text)
        if verifier.token_count(check.premise, hypothesis) > max_tokens:
            out.append(reading)
            continue
        scores = verifier.predict(check.premise, hypothesis)
        entailment = getattr(scores, "entailment", None)
        entailment = scores["entailment"] if entailment is None else entailment
        contradiction = getattr(scores, "contradiction", None)
        contradiction = scores["contradiction"] if contradiction is None else contradiction
        confirmed = entailment >= config.competing.threshold
        competing = CompetingCheck(hypothesis=hypothesis, entailment=round(float(entailment), 4),
                                   contradiction=round(float(contradiction), 4), confirmed=confirmed)
        function = reading.function if confirmed else function_of(reading.cues, {"comparison", "analogy"})
        out.append(reading.model_copy(update={"competing": competing, "function": function}))
    return out


def episode_readings(run_id, candidates, evidence, sentences, parsed, mentions, links, clusters, config,
                     verifier_factory, max_tokens: int):
    """Readings of the accepted candidates of one episode. ``verifier_factory`` is called only when
    a comparison reading needs the second hypothesis."""
    accepted = [row for row in candidates if row.decision == "accepted"]
    ordered = sorted(sentences, key=lambda s: s.char_start)
    spans = [(m.char_start, m.char_end) for m in mentions] + [(l.char_start, l.char_end) for l in links]
    index = cluster_index(clusters)
    readings = []
    for row in accepted:
        sentence = sentence_at(ordered, row.head_char_start)
        other = sentence_at(ordered, row.tail_char_start)
        usable = sentence is not None and other is not None and sentence.sentence_id == other.sentence_id
        readings.append(read_candidate(run_id, row, parsed.get(sentence.sentence_id) if usable else None,
                                       spans, index, config))
    if any(r.function in ("analogy", "rhetorical_comparison") for r in readings):
        supported = {row.candidate_id for row in evidence if row.decision == "supported"}
        if any(r.candidate_id in supported and r.function in ("analogy", "rhetorical_comparison") for r in readings):
            readings = confirm_comparisons(readings, evidence, verifier_factory(), config, max_tokens)
    return readings
