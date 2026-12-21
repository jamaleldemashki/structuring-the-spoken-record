"""RDF terms written as N-Triples (RDF 1.1 N-Triples), one triple per line, straight to a gzip file.

The export is several million triples. Building them as an in-memory graph would hold all of
them at once (rdflib keeps several indexes per triple), so each resource is written as soon as it
is made and memory stays at what the build's records take. The escaping follows the N-Triples
grammar: IRIs are checked, not repaired; strings escape the quote, the backslash, line breaks and
the other control characters. Two independent parsers read the result in the tests (rdflib and
Oxigraph).
"""

from __future__ import annotations

import gzip
import re
from decimal import Decimal
from pathlib import Path

ONTOLOGY = "https://spoken-record.example/ontology#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
XSD = "http://www.w3.org/2001/XMLSchema#"
OWL = "http://www.w3.org/2002/07/owl#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
PROV = "http://www.w3.org/ns/prov#"
OA = "http://www.w3.org/ns/oa#"
DCTERMS = "http://purl.org/dc/terms/"
SCHEMA = "https://schema.org/"
WIKIDATA = "http://www.wikidata.org/entity/"

PREFIXES = {"sr": ONTOLOGY, "rdf": RDF, "rdfs": RDFS, "xsd": XSD, "owl": OWL, "skos": SKOS, "prov": PROV,
            "oa": OA, "dcterms": DCTERMS, "schema": SCHEMA, "wd": WIKIDATA}

# Characters an IRIREF may not hold (N-Triples 1.1, production IRIREF).
NOT_IN_IRI = re.compile(r'[\x00-\x20<>"{}|^`\\]')
ESCAPES = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r"}
NEEDS_ESCAPE = re.compile(r'["\\\x00-\x1f\x7f]')


def iri(value: str) -> str:
    if not value or NOT_IN_IRI.search(value) or ":" not in value:
        raise ValueError(f"not an absolute IRI: {value!r}")
    return f"<{value}>"


def name(prefixed: str) -> str:
    """`sr:Passage` written out as an IRI."""
    prefix, local = prefixed.split(":", 1)
    return iri(PREFIXES[prefix] + local)


def _escape(match: re.Match) -> str:
    char = match.group(0)
    return ESCAPES.get(char) or f"\\u{ord(char):04X}"


def string(value: str) -> str:
    return '"' + NEEDS_ESCAPE.sub(_escape, value) + '"'


def typed(lexical: str, datatype: str) -> str:
    return f"{string(lexical)}^^<{XSD}{datatype}>"


def literal(value) -> str:
    """A Python value as a literal of the matching XSD datatype. Floats are xsd:double; use
    `decimal` for seconds, which are decimals."""
    if isinstance(value, bool):
        return typed("true" if value else "false", "boolean")
    if isinstance(value, int):
        return typed(str(value), "integer")
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("RDF has no literal for NaN or infinity here")
        return typed(repr(value), "double")
    if isinstance(value, str):
        return string(value)
    raise TypeError(f"no literal for {type(value).__name__}")


def decimal(value: float) -> str:
    return typed(format(Decimal(repr(float(value))).normalize(), "f"), "decimal")


def datetime(value: str) -> str:
    return typed(value, "dateTime")


def any_uri(value: str) -> str:
    return typed(value, "anyURI")


class TripleFile:
    """One gzipped N-Triples file. The gzip header holds no time or name, so the same triples
    give the same bytes."""

    def __init__(self, path: Path):
        self.path = path
        self._raw = path.open("wb")
        self._file = gzip.GzipFile(filename="", mode="wb", fileobj=self._raw, mtime=0, compresslevel=6)
        self.count = 0
        self._lines: list[str] = []

    def add(self, subject: str, predicate: str, obj: str) -> None:
        self._lines.append(f"{subject} {predicate} {obj} .\n")
        self.count += 1
        if len(self._lines) >= 50_000:
            self.flush()

    def flush(self) -> None:
        if self._lines:
            self._file.write("".join(self._lines).encode("utf-8"))
            self._lines.clear()

    def close(self) -> None:
        self.flush()
        self._file.close()
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
