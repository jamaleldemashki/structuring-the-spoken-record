"""Structural validation of the semantic export with the SHACL shapes (ontology/shapes.ttl).

Two engines read the same shapes:

* pySHACL, the reference implementation in Python, on graphs that fit in memory (the tests and a
  sample of HoP). rdflib keeps several indexes per triple, so a whole archive of several million
  triples does not fit on the 8 GB machine the thesis runs on.
* `oxigraph_results`, which turns each constraint of the shapes into one SPARQL query and runs it
  in Oxigraph, an embedded store, over the whole export. It understands the part of SHACL the
  shapes use (targetClass; property shapes with a single-IRI path and minCount, maxCount, class,
  datatype, minInclusive, maxInclusive, minLength, in, nodeKind IRI, lessThan, equals; SPARQL
  constraints) and refuses anything else, so a shape it cannot read is never skipped. The tests
  run both engines on exports with every kind of error and require the same focus nodes per shape.

SHACL counts a node as an instance of a class if it has the class or a subclass of it as rdf:type
(SHACL 2.1.3.1). Instead of following rdfs:subClassOf in every query, `close_types` adds the
superclasses to the store once, so the queries look the type up directly.

Conformance means no validation result (SHACL 3.6.1.1). It is structural: a conforming export can
still hold wrong statements, which is what the verdicts and the evidence are about.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection

SH = Namespace("http://www.w3.org/ns/shacl#")
SHAPES = Path(__file__).parent / "ontology" / "shapes.ttl"
TYPED = "rdf:type"
PREFIX = ("PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\n"
          "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n")
KNOWN = {SH.path, SH.minCount, SH.maxCount, SH["class"], SH.datatype, SH.minInclusive, SH.maxInclusive,
         SH.minLength, SH["in"], SH.nodeKind, SH.lessThan, SH.equals, SH.message, RDF.type}


@dataclass(frozen=True)
class Constraint:
    shape: str
    message: str
    query: str


def term(node) -> str:
    if isinstance(node, URIRef):
        return f"<{node}>"
    if isinstance(node, Literal):
        return node.n3()
    raise ValueError(f"the shapes use a term the translation does not read: {node!r}")


def local(shape) -> str:
    return str(shape).rsplit("#", 1)[-1]


def constraints(shapes: Graph) -> list[Constraint]:
    found = []
    for shape in sorted(shapes.subjects(RDF.type, SH.NodeShape)):
        classes = sorted(shapes.objects(shape, SH.targetClass))
        if not classes:
            continue
        target = f"VALUES ?target {{ {' '.join(term(c) for c in classes)} }} ?this {TYPED} ?target ."
        default = str(shapes.value(shape, SH.message) or local(shape))
        for prop in shapes.objects(shape, SH.property):
            unknown = set(shapes.predicates(prop)) - KNOWN
            if unknown:
                raise ValueError(f"{local(shape)}: SHACL parameters the translation does not read: {sorted(unknown)}")
            path = shapes.value(prop, SH.path)
            if not isinstance(path, URIRef):
                raise ValueError(f"{local(shape)}: only single-IRI paths are translated")
            p, message = term(path), str(shapes.value(prop, SH.message) or default)

            def add(body: str, select: str = "SELECT DISTINCT ?this ?value", tail: str = ""):
                found.append(Constraint(local(shape), message, f"{PREFIX}{select} WHERE {{ {target} {body} }}{tail}"))

            if (n := shapes.value(prop, SH.minCount)) is not None:
                if int(n) == 1:
                    add(f"FILTER NOT EXISTS {{ ?this {p} ?any }}", "SELECT DISTINCT ?this")
                else:
                    add(f"OPTIONAL {{ ?this {p} ?value }}", "SELECT ?this (COUNT(DISTINCT ?value) AS ?count)",
                        f" GROUP BY ?this HAVING (COUNT(DISTINCT ?value) < {int(n)})")
            if (n := shapes.value(prop, SH.maxCount)) is not None:
                if int(n) == 1:
                    add(f"?this {p} ?value, ?other FILTER (!sameTerm(?value, ?other))", "SELECT DISTINCT ?this")
                else:
                    add(f"?this {p} ?value", "SELECT ?this (COUNT(DISTINCT ?value) AS ?count)",
                        f" GROUP BY ?this HAVING (COUNT(DISTINCT ?value) > {int(n)})")
            if (c := shapes.value(prop, SH["class"])) is not None:
                add(f"?this {p} ?value FILTER NOT EXISTS {{ ?value {TYPED} {term(c)} }}")
            if (d := shapes.value(prop, SH.datatype)) is not None:
                add(f"?this {p} ?value FILTER (!isLiteral(?value) || datatype(?value) != {term(d)})")
            if (x := shapes.value(prop, SH.minInclusive)) is not None:
                add(f"?this {p} ?value FILTER (!COALESCE(?value >= {term(x)}, false))")
            if (x := shapes.value(prop, SH.maxInclusive)) is not None:
                add(f"?this {p} ?value FILTER (!COALESCE(?value <= {term(x)}, false))")
            if (x := shapes.value(prop, SH.minLength)) is not None:
                add(f"?this {p} ?value FILTER (isBlank(?value) || !COALESCE(STRLEN(STR(?value)) >= {int(x)}, false))")
            if (x := shapes.value(prop, SH["in"])) is not None:
                values = ", ".join(term(v) for v in Collection(shapes, x))
                add(f"?this {p} ?value FILTER (?value NOT IN ({values}))")
            if (x := shapes.value(prop, SH.nodeKind)) is not None:
                if x != SH.IRI:
                    raise ValueError(f"{local(shape)}: only sh:nodeKind sh:IRI is translated")
                add(f"?this {p} ?value FILTER (!isIRI(?value))")
            if (x := shapes.value(prop, SH.lessThan)) is not None:
                add(f"?this {p} ?value . ?this {term(x)} ?other FILTER (!COALESCE(?value < ?other, false))")
            if (x := shapes.value(prop, SH.equals)) is not None:
                q = term(x)
                add(f"{{ ?this {p} ?value FILTER NOT EXISTS {{ ?this {q} ?value }} }} UNION "
                    f"{{ ?this {q} ?value FILTER NOT EXISTS {{ ?this {p} ?value }} }}")
        for sparql in shapes.objects(shape, SH.sparql):
            select = str(shapes.value(sparql, SH.select))
            prefixes = "".join(f"PREFIX {shapes.value(d, SH.prefix)}: <{shapes.value(d, SH.namespace)}>\n"
                               for owner in shapes.objects(sparql, SH.prefixes)
                               for d in shapes.objects(owner, SH.declare))
            query = select.replace("$this", "?this")
            where = re.search(r"WHERE\s*\{", query, re.I)
            if where is None:
                raise ValueError(f"{local(shape)}: a SPARQL constraint without WHERE")
            query = query[:where.end()] + f" {target} " + query[where.end():]
            query = re.sub(r"SELECT\s+(?!DISTINCT)(?=\?this\s+\?value\s+WHERE)", "SELECT DISTINCT ", query, count=1)
            found.append(Constraint(local(shape), str(shapes.value(sparql, SH.message) or default),
                                    PREFIX + prefixes + query))
    return found


def load_shapes(path: Path = SHAPES) -> Graph:
    g = Graph()
    g.parse(path, format="turtle")
    return g


def close_types(store) -> int:
    """Give every typed node the superclasses of its types as well; the number of triples added."""
    before = len(store)
    store.update(PREFIX + "INSERT { ?x rdf:type ?super } WHERE { ?x rdf:type ?class . ?class rdfs:subClassOf+ ?super }")
    return len(store) - before


def oxigraph_results(store, shapes: Graph | None = None, samples: int = 3) -> list[dict]:
    """Each constraint with the number of results and a few focus nodes, from Oxigraph. The store
    must hold the type closure (`close_types`)."""
    from time import perf_counter

    out = []
    for c in constraints(shapes or load_shapes()):
        started = perf_counter()
        rows = list(store.query(c.query))
        nodes = sorted({str(row["this"].value) for row in rows})
        out.append({"shape": c.shape, "message": c.message, "results": len(rows), "focus_nodes": len(nodes),
                    "sample": nodes[:samples], "seconds": round(perf_counter() - started, 3), "_nodes": nodes})
    return out


def focus_by_shape(results: list[dict]) -> dict[str, set[str]]:
    by_shape: dict[str, set[str]] = {}
    for r in results:
        by_shape.setdefault(r["shape"], set()).update(r["_nodes"])
    return {k: v for k, v in by_shape.items() if v}


def pyshacl_focus_by_shape(data: Graph, shapes: Graph | None = None) -> tuple[bool, dict[str, set[str]]]:
    """pySHACL's results on an in-memory graph, as focus nodes per node shape."""
    import pyshacl

    shapes = shapes or load_shapes()
    conforms, report, _ = pyshacl.validate(data, shacl_graph=shapes, inference="none", advanced=False,
                                           allow_warnings=False, abort_on_first=False)
    owner = {prop: shape for shape in shapes.subjects(RDF.type, SH.NodeShape) for prop in shapes.objects(shape, SH.property)}
    owner.update({c: shape for shape in shapes.subjects(RDF.type, SH.NodeShape) for c in shapes.objects(shape, SH.sparql)})
    by_shape: dict[str, set[str]] = {}
    for result in report.subjects(RDF.type, SH.ValidationResult):
        source = report.value(result, SH.sourceShape)
        shape = owner.get(source, source)
        by_shape.setdefault(local(shape), set()).add(str(report.value(result, SH.focusNode)))
    return bool(conforms), by_shape
