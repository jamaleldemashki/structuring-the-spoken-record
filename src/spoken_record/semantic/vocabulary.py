"""The archive's own terms: its entity types, its predicates (from the registry) and its episode
facets, under {base}vocabulary/. The ontology holds what every archive shares; this file holds
what the domain settings of one archive say (ADR-0024), so a podcast on another subject brings
its own types and predicates without changing the ontology."""

from __future__ import annotations

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS, XSD

from spoken_record.semantic.rdf import CATEGORY_CLASS
from spoken_record.semantic.terms import ONTOLOGY, PREFIXES, WIKIDATA

SR = Namespace(ONTOLOGY)


def vocabulary(source, base: str, extraction_labels: dict[str, str]) -> bytes:
    """Turtle of the archive's vocabulary. rdflib sorts what it writes, so the bytes depend
    only on the terms."""
    voc = Namespace(f"{base}vocabulary/")
    g = Graph()
    for prefix, namespace in PREFIXES.items():
        g.bind(prefix, namespace)
    g.bind("voc", voc)
    site, registry = source.web.site, source.registry
    displays = {t.type: t for t in site.entity_types}
    types = sorted({n["type"] for n in source.graph["nodes"]} | set(displays)
                   | {t for p in registry.predicates for t in (*p.subject_types, *p.object_types)})
    for name in types:
        cls = voc[name]
        g.add((cls, RDF.type, OWL.Class))
        g.add((cls, RDFS.subClassOf, SR.Entity))
        g.add((cls, RDFS.label, Literal(displays[name].label if name in displays else name, lang="en")))
        if name in extraction_labels:
            g.add((cls, SR.extractionExpression, Literal(extraction_labels[name])))
    scheme = voc["predicates"]
    g.add((scheme, RDF.type, SKOS.ConceptScheme))
    g.add((scheme, DCTERMS.title, Literal(f"Predicates of {site.title}", lang="en")))
    g.add((scheme, SR.version, Literal(registry.version)))
    for p in registry.predicates:
        term = voc[p.id]
        for cls in (SR.Predicate, SKOS.Concept):
            g.add((term, RDF.type, cls))
        g.add((term, SKOS.inScheme, scheme))
        g.add((term, SR.identifier, Literal(p.id)))
        g.add((term, SKOS.prefLabel, Literal(p.wording, lang="en")))
        g.add((term, SR.wording, Literal(p.wording)))
        g.add((term, SR.inverseWording, Literal(p.inverse_wording)))
        g.add((term, SKOS.definition, Literal(p.definition, lang="en")))
        for t in p.subject_types:
            g.add((term, SR.subjectType, voc[t]))
        for t in p.object_types:
            g.add((term, SR.objectType, voc[t]))
        g.add((term, SR.directed, Literal(p.directed)))
        g.add((term, SR.symmetric, Literal(p.symmetric)))
        g.add((term, SR.category, SR[CATEGORY_CLASS[p.category].split(":")[1]]))
        if p.stance:
            g.add((term, SR.stance, SR[p.stance]))
        if p.lineage:
            g.add((term, SR.lineage, Literal(p.lineage)))
        if p.extraction is not None:
            for expression in (p.extraction.prompt_label, *p.extraction.wordings):
                g.add((term, SR.extractionExpression, Literal(expression)))
        if p.experimental:
            g.add((term, SR.experimental, Literal(True)))
        if p.polarity_neutral:
            g.add((term, SR.polarityNeutral, Literal(True)))
        g.add((term, SR.verificationTemplate, Literal(p.verification.template)))
        g.add((term, SR.minSupportedPassages, Literal(p.evidence.min_supported_passages, datatype=XSD.integer)))
        for flag in ("subject_later", "overlap", "object_not_after"):
            if getattr(p.temporal, flag):
                g.add((term, SR.temporalRestriction, Literal(flag)))
        if p.external.wikidata_property:
            g.add((term, SR.wikidataProperty, URIRef(WIKIDATA + p.external.wikidata_property)))
            g.add((term, SR.wikidataDirection, Literal(p.external.direction)))
        if p.display.group:
            g.add((term, SR.displayGroup, Literal(p.display.group)))
        g.add((term, SR.hidden, Literal(p.display.hidden)))
    facets = sorted({k for e in source.graph["episodes"] for k in (e.get("facets") or {})})
    labels = {site.series_facet: site.series_label, site.era_facet: site.era_label}
    for facet in facets:
        prop = voc[facet]
        g.add((prop, RDF.type, OWL.DatatypeProperty))
        g.add((prop, RDFS.label, Literal(labels.get(facet) or facet.replace("_", " "), lang="en")))
        g.add((prop, RDFS.domain, SR.Episode))
    assert not any(isinstance(node, BNode) for triple in g for node in triple)
    return g.serialize(format="turtle").encode("utf-8")
