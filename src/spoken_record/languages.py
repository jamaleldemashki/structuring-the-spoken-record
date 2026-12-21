"""The language of an episode: the value from the source, and the code the pipeline works with.

Metadata files and transcription tools write a language in different ways: "en", "en-US", "en_GB",
"EN". The episode record keeps the value as the source gave it (``Episode.language``). Processing
uses ``processing_language``: the primary subtag of a language tag (BCP 47, RFC 5646 section 2.1),
lowercased, with "_" read as "-". Tags are case-insensitive and region, script and variant
subtags do not change the language, so "en-US", "en-GB" and "EN" are all processed as "en".

A value that is not a language tag ("English", "", missing) is processed as "und", the code for an
undetermined language (ISO 639-2), and reported (``language_status``). It is never guessed from the
text. A three-letter code such as "eng" is a well-formed tag but not the registered one for English
(RFC 5646 section 2.2.1 keeps the two-letter code where ISO 639-1 has one), so it stays "eng" and
the build reports that English steps did not run.

Which steps can work in which language is stated once, in ``SUPPORT``. English is the language the
pipeline is made for; the models it loads (GLiNER, FCoref, GLiREL, the NLI model, spaCy's
``en_core_web_sm``) are English models.
"""

import re

UNDETERMINED = "und"
_TAG = re.compile(r"([a-z]{2,8})(?:-[a-z0-9]{1,8})*")

# Steps that depend on the language, and the processing languages they support.
SUPPORT = {
    "sentence_splitting": {"en"},      # passages.sentence_boundaries, spaCy's English tokenizer
    "discourse_roles": {"en"},         # roles.py, the parse of en_core_web_sm
}


def processing_language(value: str | None) -> str:
    """The code the pipeline processes an episode in: the primary subtag, or "und"."""
    tag = (value or "").strip().replace("_", "-").lower()
    match = _TAG.fullmatch(tag)
    if not match or match.group(1) == UNDETERMINED:
        return UNDETERMINED
    primary = match.group(1)
    # Primary subtags of 4 to 8 letters are reserved or registered for whole languages only in
    # theory; none is in use, so they are treated as not a language tag.
    return primary if len(primary) <= 3 else UNDETERMINED


def language_status(value: str | None) -> str:
    """How the source's value relates to the processing language.

    as_given      the value is the processing code itself ("en")
    normalised    a tag of the same language written otherwise ("en-US", "EN", "en_GB")
    undetermined  no value, or "und"
    not_a_tag     a value that is not a language tag ("English"); processed as "und"
    """
    code = processing_language(value)
    given = (value or "").strip()
    if code == UNDETERMINED:
        return "undetermined" if given.lower() in ("", UNDETERMINED) else "not_a_tag"
    return "as_given" if given == code else "normalised"


def supports(step: str, language: str) -> bool:
    """Whether ``step`` can run for an episode with this processing language."""
    return language in SUPPORT[step]
