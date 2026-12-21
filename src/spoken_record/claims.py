"""Bounded claim extraction (master plan 4.4): three families of claims a thinker is said to hold,
read from the dependency parse of one sentence. No model writes or completes a proposition; each
part of a claim is a span of the transcript.

* **Attributed causation** (family A): "the Stoics think that emotions are caused by judgments".
  Cause and effect are the subject and agent of a causal verb ("cause", "produce"), or the subject
  and the "from" of a verb of origin ("arise from", "stem from").
* **Necessary condition** (family B): "he says that no action can be virtuous unless it is guided
  by right reason". The forms are "no ... unless", "not ... unless", "only if", "requires",
  "is necessary for" and "not ... without". The claim states that the condition is necessary for
  the conditioned; it never says it is sufficient, and no form is read as sufficiency.
* **Proposition-specific agreement and disagreement** (family C): "like the Stoics, he thinks that
  some emotions are morally bad", "X agrees with Y that P", "X rejects the view that P", "X
  disagrees with Y about Z". The agreement is about the proposition, with its scope ("some
  emotions"); it is never turned into a general agreement between the two.

A claim is only read inside an attribution frame: someone says, thinks or holds it ("X thinks
that", "X goes so far as to say that", "according to X", "for X, ..."). The one it is attributed to
is a named mention, a pronoun linked by coreference, or the speaker ("I", "we"); a claim of
someone the episode does not name is not kept. Polarity, hedges and quantifiers are recorded,
and so is the sentence's function (an objection or an example states no position).

A claim between two concepts ("judgments" and "emotions") also gives a concept relation of the
registry ("causes", "necessary_for"), checked with NLI like the other relations
(``ConceptCheck``). Only a supported one is shown as a relation, attributed to its source.
"""

from __future__ import annotations

import bisect

from spoken_record.adapters.base import stable_id
from spoken_record.discourse import (Parsed, climb, frames, function_of, hypothetical_cue, inside, lemma,
                                     objection_cue, qualification_cues, quotation_cue, subject_of)
from spoken_record.discourse_models import Claim, ClaimEnd, ConceptCheck, DiscourseConfig, Span


class Ends:
    """The mentions and pronoun links of one episode, found by position."""

    def __init__(self, mentions, links, assignments, lex):
        self.mentions = sorted(mentions, key=lambda m: (m.char_start, m.char_end))
        self.starts = [m.char_start for m in self.mentions]
        self.links = [l for l in links if l.decision == "linked"]
        self.entity = {a.mention_id: a.corpus_entity_id for a in assignments}
        self.by_id = {m.mention_id: m for m in mentions}
        self.lex = lex

    def covering(self, start: int, end: int):
        i = bisect.bisect_right(self.starts, start)
        found = [m for m in self.mentions[max(0, i - 8):i + 1] if m.char_start <= start and end <= m.char_end]
        return found[0] if found else None

    def within(self, span: Span) -> list:
        i = bisect.bisect_left(self.starts, span.char_start)
        out = []
        for m in self.mentions[i:]:
            if m.char_start >= span.char_end:
                break
            if m.char_end <= span.char_end:
                out.append(m)
        return out

    def end_of(self, parsed: Parsed, token) -> ClaimEnd | None:
        """The named mention, linked pronoun or speaker a token stands for."""
        start, end = parsed.start(token), parsed.end(token)
        if token.lower_ in self.lex.narrator_subjects:
            return ClaimEnd(kind="narrator", source_id=None, text=token.text, char_start=start, char_end=end)
        mention = self.covering(start, end)
        if mention is not None:
            return ClaimEnd(kind="mention", source_id=mention.mention_id, text=mention.text,
                            char_start=mention.char_start, char_end=mention.char_end,
                            episode_entity_id=self.entity.get(mention.mention_id), named_mention_id=mention.mention_id,
                            named_text=mention.text)
        link = next((l for l in self.links if l.char_start <= start and end <= l.char_end), None)
        if link is not None:
            anchors = [self.by_id[m] for m in link.anchor_mention_ids if m in self.by_id and self.by_id[m].char_end <= link.char_start]
            named = max(anchors, key=lambda m: (m.char_end, m.mention_id)) if anchors else None
            return ClaimEnd(kind="coreference_reference", source_id=link.reference_id, text=link.text,
                            char_start=link.char_start, char_end=link.char_end, episode_entity_id=link.corpus_entity_id,
                            named_mention_id=named.mention_id if named else None, named_text=named.text if named else None)
        return None


def clause_tokens(clause, exclude=()):
    """The words of a clause without its "that" and without the parts in ``exclude``."""
    tokens = [t for t in clause.subtree if not any(inside(t, x) for x in exclude)]
    mark = next((c for c in clause.children if c.dep_ == "mark" and c.lower_ == "that"), None)
    if mark is not None:
        tokens = [t for t in tokens if t.i > mark.i]
    while tokens and (tokens[0].dep_ == "mark" or tokens[0].is_punct or tokens[0].is_space):
        tokens = tokens[1:]
    while tokens and (tokens[-1].is_punct or tokens[-1].is_space):
        tokens = tokens[:-1]
    return tokens


def subtree(token):
    return list(token.subtree)


def child(token, dep, word=None):
    return next((c for c in token.children if c.dep_ == dep and (word is None or c.lower_ == word)), None)


def negated(head, lex) -> bool:
    if any(c.dep_ == "neg" for c in head.children):
        return True
    subject = subject_of(head)
    if subject is not None and (subject.lower_ in lex.negative_determiners
                                or any(c.dep_ == "det" and c.lower_ in lex.negative_determiners for c in subject.children)):
        return True
    return False


def causation(clause, lex):
    """(form, cause token, effect token) of the causal statements in a clause."""
    for verb in clause.subtree:
        if verb.pos_ != "VERB":
            continue
        word = lemma(verb)
        if word in lex.cause_verbs or (word == "bring" and child(verb, "prt", "about")):
            agent = child(verb, "agent")
            cause = child(agent, "pobj") if agent is not None else None
            effect = child(verb, "nsubjpass")
            if cause is not None and effect is not None:
                yield "caused_by", cause, effect
                continue
            subject, obj = child(verb, "nsubj"), child(verb, "dobj")
            if subject is not None and obj is not None:
                yield "causes", subject, obj
        if word in lex.origin_verbs:
            source = next((child(p, "pobj") for p in verb.children if p.dep_ == "prep" and p.lower_ == "from"), None)
            subject = child(verb, "nsubj")
            if source is not None and subject is not None:
                yield "arises_from", source, subject


def necessity(clause, lex):
    """(form, condition tokens, conditioned tokens) of the necessary conditions in a clause."""
    head = clause
    for sub in head.children:
        if sub.dep_ != "advcl":
            continue
        marks = [c for c in sub.children if c.dep_ == "mark"]
        words = {m.lower_ for m in marks}
        if "unless" in words and negated(head, lex):
            yield "no_unless", clause_tokens(sub), clause_tokens(head, [sub])
        if "if" in words and (child(sub, "advmod", "only") is not None
                              or any(m.i > 0 and m.doc[m.i - 1].lower_ == "only" for m in marks)):
            yield "only_if", clause_tokens(sub), clause_tokens(head, [sub])
    for prep in head.children:
        if prep.dep_ == "prep" and prep.lower_ == "without" and negated(head, lex) and child(prep, "pobj") is not None:
            yield "without", subtree(child(prep, "pobj")), clause_tokens(head, [prep])
    for token in clause.subtree:
        if token.pos_ == "VERB" and lemma(token) in lex.requirement_verbs:
            subject, obj = child(token, "nsubj"), child(token, "dobj")
            # "A requires B" between two things; "requires us to do X" is an obligation, not a condition,
            # and "requires no more than B" is an amount: B is enough, which says nothing of need.
            if subject is not None and obj is not None and obj.pos_ != "PRON" and subject.pos_ != "PRON" \
                    and not any(c.dep_ in ("xcomp", "ccomp") for c in token.children) \
                    and not any(c.dep_ == "prep" and c.lower_ == "than" for c in obj.children):
                yield "requires", subtree(obj), subtree(subject)
        if lemma(token) in lex.necessity_adjectives and token.dep_ in ("acomp", "amod"):
            holder = token.head if token.dep_ == "acomp" else token.head.head
            noun = token if token.dep_ == "acomp" else token.head
            subject = subject_of(holder)
            target = next((child(p, "pobj") for p in noun.children if p.dep_ == "prep" and p.lower_ in ("for", "of", "to")), None)
            if subject is not None and target is not None:
                yield "necessary_for", subtree(subject), subtree(target)


def other_party(frame, lex):
    """The other side of an agreement: "agrees with Y", "like Y, X thinks", "unlike Y"."""
    verb = frame.verb
    for prep in verb.children:
        if prep.dep_ != "prep" or child(prep, "pobj") is None:
            continue
        if prep.lower_ in lex.shared_view_prepositions:
            return "agrees", child(prep, "pobj")
        if prep.lower_ in lex.contrast_prepositions:
            return "disagrees", child(prep, "pobj")
        if prep.lower_ == "with" and lemma(verb) in lex.agreement_verbs + lex.disagreement_words:
            return ("agrees" if lemma(verb) in lex.agreement_verbs else "disagrees"), child(prep, "pobj")
    return None, None


def stance_of(frame, lex) -> str:
    word = lemma(frame.verb)
    if word in lex.rejection_verbs:
        return "rejects" if not frame.negated else "accepts"
    if word in lex.acceptance_verbs:
        return "accepts" if not frame.negated else "rejects"
    return "does_not_hold" if frame.negated else "holds"


def topic_frames(parsed: Parsed, lex):
    """"X disagrees with Y about Z", "X agrees with Y on Z": an agreement about a topic, not a full proposition."""
    for verb in parsed.doc:
        if verb.pos_ != "VERB" or lemma(verb) not in lex.agreement_verbs + lex.disagreement_words:
            continue
        subject = subject_of(verb)
        with_ = next((child(p, "pobj") for p in verb.children if p.dep_ == "prep" and p.lower_ == "with"), None)
        about = next((child(p, "pobj") for p in verb.children if p.dep_ == "prep" and p.lower_ in ("about", "on", "over")), None)
        if subject is not None and with_ is not None and about is not None:
            yield subject, verb, with_, about


def make_claim(run_id, parsed, ends, family, form, source, stance, other, reporting, proposition, slots, qualifications,
               function, polarity="positive"):
    sentence = parsed.sentence
    key = "|".join([family, form, *(f"{k}:{v.char_start}-{v.char_end}" for k, v in sorted(slots.items()))])
    return Claim(created_by_run_id=run_id, claim_id=stable_id("cl", sentence.sentence_id, key),
                 episode_id=sentence.episode_id, transcript_version_id=sentence.transcript_version_id,
                 sentence_id=sentence.sentence_id, passage_id=sentence.passage_id,
                 char_start=sentence.char_start, char_end=sentence.char_end, family=family, form=form,
                 source=source, stance=stance, other=other, reporting=reporting, proposition=proposition, slots=slots,
                 slot_mentions={k: [m.mention_id for m in ends.within(v)] for k, v in sorted(slots.items())},
                 polarity=polarity, qualifications=qualifications, function=function)


def frame_function(parsed, frame, source, lex) -> str:
    cues = [c for c in (hypothetical_cue(parsed, frame.verb, lex, None), objection_cue(parsed, frame.verb, lex),
                        quotation_cue(parsed, parsed.start(frame.verb), None, lex)) if c is not None]
    found = function_of(cues)
    if found != "historical_assertion":
        return found
    return "narrator_interpretation" if source.kind == "narrator" else "philosophical_attribution"


def for_frames(parsed: Parsed, ends: Ends):
    """"For Aristotle, the soul is ...": "for" with a named person or school at the start of the sentence."""
    from spoken_record.discourse import Frame
    out = []
    for token in parsed.doc:
        if token.lower_ == "for" and token.dep_ == "prep" and token.i <= 3 and token.head.dep_ == "ROOT":
            pobj = child(token, "pobj")
            mention = ends.covering(parsed.start(pobj), parsed.end(pobj)) if pobj is not None else None
            if mention is not None and mention.type in ("Person", "School", "Group"):
                out.append(Frame(pobj, token, token.head, False, "for_x"))
    return out


def sentence_claims(run_id, parsed: Parsed, ends: Ends, config: DiscourseConfig) -> list[Claim]:
    lex, settings = config.lexicon, config.claims
    families = set(settings.families)
    out = {}
    for frame in frames(parsed, lex) + for_frames(parsed, ends):
        source = ends.end_of(parsed, frame.source)
        if source is None:
            continue
        clause = frame.clause
        proposition = parsed.span(clause_tokens(clause))
        if proposition.char_end - proposition.char_start > settings.max_proposition_characters:
            continue
        stance = stance_of(frame, lex)
        reporting = parsed.span([frame.verb])
        quals = qualification_cues(parsed, [frame.verb, clause, *[t for t in clause.subtree if t.dep_ in ("nsubj", "nsubjpass")]], lex)
        function = frame_function(parsed, frame, source, lex)
        polarity = "negative" if any(c.dep_ == "neg" for c in clause.children) else "positive"
        kind, party = other_party(frame, lex)
        # A cause or a condition is held or not held; denying one is not holding it.
        held = "does_not_hold" if stance in ("rejects", "does_not_hold") else "holds"
        if "proposition_stance" in families and (party is not None or stance in ("accepts", "rejects")):
            other = ends.end_of(parsed, party) if party is not None else None
            if party is None or other is not None:
                claim = make_claim(run_id, parsed, ends, "proposition_stance",
                                   f"{kind}_that" if kind else f"{stance}_that", source, kind or stance, other, reporting,
                                   proposition, {"proposition": proposition}, quals, function, polarity)
                out[claim.claim_id] = claim
        if "attributed_causation" in families:
            for form, cause, effect in causation(clause, lex):
                slots = {"cause": parsed.span(subtree(cause)), "effect": parsed.span(subtree(effect))}
                claim = make_claim(run_id, parsed, ends, "attributed_causation", form, source, held, None, reporting,
                                   proposition, slots, quals, function, polarity)
                out[claim.claim_id] = claim
        if "necessary_condition" in families:
            for form, condition, conditioned in necessity(clause, lex):
                if not condition or not conditioned:
                    continue
                slots = {"condition": parsed.span(condition), "conditioned": parsed.span(conditioned)}
                claim = make_claim(run_id, parsed, ends, "necessary_condition", form, source, held, None, reporting,
                                   proposition, slots, quals, function)
                out[claim.claim_id] = claim
    if "proposition_stance" in families:
        for subject, verb, with_, about in topic_frames(parsed, lex):
            source, other = ends.end_of(parsed, subject), ends.end_of(parsed, with_)
            if source is None or other is None:
                continue
            topic = parsed.span(subtree(about))
            kind = "agrees" if lemma(verb) in lex.agreement_verbs else "disagrees"
            claim = make_claim(run_id, parsed, ends, "proposition_stance", f"{kind}_about", source, kind, other,
                               parsed.span([verb]), topic, {"topic": topic},
                               qualification_cues(parsed, [verb], lex), "reported_disagreement" if kind == "disagrees"
                               else "philosophical_attribution")
            out[claim.claim_id] = claim
    return [out[k] for k in sorted(out)]


def concept_of(ends: Ends, span: Span, parsed: Parsed):
    """The concept a slot is about: the concept mention that covers the slot's head word, or the
    only concept mention inside the slot."""
    inside_slot = [m for m in ends.within(span) if m.type == "Concept"]
    root = parsed.root_of(span.char_start, span.char_end)
    if root is not None:
        covering = [m for m in inside_slot if m.char_start <= parsed.start(root) and parsed.end(root) <= m.char_end]
        if covering:
            return covering[0]
    return inside_slot[0] if len(inside_slot) == 1 else None


SLOTS = {"attributed_causation": ("cause", "effect"), "necessary_condition": ("condition", "conditioned")}


def concept_checks(run_id, claims, parsed, ends: Ends, sentences, text, config: DiscourseConfig, verification,
                   verifier_factory) -> list[ConceptCheck]:
    """NLI checks of the concept relations the claims give. The premise runs from the sentence of a
    pronoun's name to the claim's sentence, so the name the hypothesis uses is in it."""
    from spoken_record.relation_verification import evidence_policy
    from spoken_record.verification_models import NLIScores

    settings = config.claims
    order = {s.sentence_id: i for i, s in enumerate(sorted(sentences, key=lambda s: s.char_start))}
    ordered = sorted(sentences, key=lambda s: s.char_start)
    pending = []
    for claim in claims:
        predicate = settings.concept_predicates.get(claim.family)
        if predicate is None or claim.function not in ("philosophical_attribution", "narrator_interpretation") \
                or claim.stance not in ("holds",) or claim.polarity != "positive":
            continue
        first, second = SLOTS[claim.family]
        here = parsed[claim.sentence_id]
        subject, obj = concept_of(ends, claim.slots[first], here), concept_of(ends, claim.slots[second], here)
        if subject is None or obj is None or ends.entity.get(subject.mention_id) == ends.entity.get(obj.mention_id):
            continue
        start = claim.char_start
        named = claim.source.named_text if claim.source.kind != "narrator" else None
        reason = "pending"
        if claim.source.kind == "coreference_reference":
            mention = ends.by_id.get(claim.source.named_mention_id) if claim.source.named_mention_id else None
            anchor_sentence = next((s for s in ordered if mention and s.char_start <= mention.char_start < s.char_end), None)
            if anchor_sentence is None \
                    or order[claim.sentence_id] - order[anchor_sentence.sentence_id] >= settings.max_antecedent_sentences:
                reason = "missing_antecedent"
            else:
                start = anchor_sentence.char_start
        template = settings.templates[predicate]
        body = template.format(subject=subject.text, object=obj.text)
        hypothesis = (settings.attributed_prefix.format(source=named) + body[0].lower() + body[1:]) if named else body
        reverse_body = template.format(subject=obj.text, object=subject.text)
        reverse = (settings.attributed_prefix.format(source=named) + reverse_body[0].lower() + reverse_body[1:]) if named else reverse_body
        pending.append((claim, predicate, subject, obj, start, hypothesis if reason == "pending" else None, reverse, reason))
    if not pending:
        return []
    verifier = verifier_factory() if any(row[-1] == "pending" for row in pending) else None
    out = []
    for claim, predicate, subject, obj, start, hypothesis, reverse, reason in pending:
        premise = text[start:claim.char_end]
        row = dict(created_by_run_id=run_id, claim_id=claim.claim_id, predicate=predicate,
                   subject_mention_id=subject.mention_id, object_mention_id=obj.mention_id,
                   premise_start=start, premise_end=claim.char_end, hypothesis=hypothesis)
        if reason != "pending":
            out.append(ConceptCheck(**row, decision="abstain", reason=reason))
            continue
        if max(verifier.token_count(premise, hypothesis), verifier.token_count(premise, reverse)) > verification.max_tokens:
            out.append(ConceptCheck(**row, decision="abstain", reason="token_budget_exceeded"))
            continue
        scores = NLIScores.model_validate(verifier.predict(premise, hypothesis))
        backwards = NLIScores.model_validate(verifier.predict(premise, reverse))
        decision, why = evidence_policy(scores, backwards, verification)
        out.append(ConceptCheck(**row, entailment=round(scores.entailment, 4), contradiction=round(scores.contradiction, 4),
                                decision=decision, reason=why))
    return out


def episode_claims(run_id, parsed: dict[str, Parsed], mentions, links, assignments, config: DiscourseConfig):
    ends = Ends(mentions, links, assignments, config.lexicon)
    out = []
    for sentence_id in sorted(parsed, key=lambda k: parsed[k].sentence.char_start):
        out.extend(sentence_claims(run_id, parsed[sentence_id], ends, config))
    return out, ends
