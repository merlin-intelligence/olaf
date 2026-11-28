"""Tests against a real Oxigraph server — skipped unless OLAF_TEST_OXIGRAPH is set,
e.g. OLAF_TEST_OXIGRAPH=http://localhost:7878 pytest tests/test_oxigraph_integration.py
Each test works in its own throwaway named graph."""
import os
import uuid

import httpx
import pytest

from olaf.ontology import OntologyStore

OXIGRAPH = os.environ.get("OLAF_TEST_OXIGRAPH")
pytestmark = pytest.mark.skipif(not OXIGRAPH, reason="set OLAF_TEST_OXIGRAPH to run against Oxigraph")

ONTOLOGY = """
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix ex:   <http://example.org/test#> .
ex:Employee a owl:Class ; rdfs:subClassOf ex:Person , [
    a owl:Restriction ; owl:onProperty ex:worksFor ; owl:someValuesFrom ex:Organization ] .
ex:Person a owl:Class .
ex:Organization a owl:Class .
ex:worksFor a owl:ObjectProperty .
ex:Employee <urn:olaf:extractedFrom> <urn:olaf:chunk:1> .
"""


@pytest.fixture
def ontology_id():
    oid = f"test_{uuid.uuid4().hex[:12]}"
    graph = f"urn:olaf:{oid}"
    httpx.put(f"{OXIGRAPH}/store", params={"graph": graph}, content=ONTOLOGY,
              headers={"Content-Type": "text/turtle"}).raise_for_status()
    yield oid
    httpx.delete(f"{OXIGRAPH}/store", params={"graph": graph})


async def test_reasoner_input_keeps_restrictions(ontology_id):
    nt = (await OntologyStore(url=OXIGRAPH).reasoner_input(ontology_id)).decode()
    # The restriction's own triples (subject: a blank node) must reach the reasoner.
    assert "<http://www.w3.org/2002/07/owl#onProperty> <http://example.org/test#worksFor>" in nt
    assert "<http://www.w3.org/2002/07/owl#someValuesFrom> <http://example.org/test#Organization>" in nt
    assert "urn:olaf:extractedFrom" not in nt


async def test_sparql_query_rejects_updates_and_service(ontology_id):
    onto = OntologyStore(url=OXIGRAPH)
    for query in ("DROP ALL", "SELECT * WHERE { SERVICE <http://169.254.169.254/> { ?s ?p ?o } }"):
        with pytest.raises(ValueError):
            await onto.sparql_query(query)
    result = await onto.sparql_query(f"ASK {{ GRAPH <urn:olaf:{ontology_id}> {{ ?s ?p ?o }} }}")
    assert result["boolean"] is True


ORPHANS = """
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix ex:   <http://example.org/test#> .
ex:Supplier a owl:Class ; rdfs:label "Supplier"@en .
ex:Lonely a owl:Class ; rdfs:label "Lonely"@en .
ex:Acme a owl:NamedIndividual , ex:Supplier ; rdfs:label "Acme"@en .
ex:Nobody a owl:NamedIndividual ; rdfs:label "Nobody"@en .
ex:Acme <urn:olaf:extractedFrom> <urn:olaf:chunk:1> .
"""


async def test_orphans_count_class_membership_as_a_relation():
    oid = f"test_{uuid.uuid4().hex[:12]}"
    graph = f"urn:olaf:{oid}"
    httpx.put(f"{OXIGRAPH}/store", params={"graph": graph}, content=ORPHANS,
              headers={"Content-Type": "text/turtle"}).raise_for_status()
    try:
        orphans = {o["uri"].rsplit("#", 1)[1] for o in await OntologyStore(url=OXIGRAPH).orphans(oid)}
    finally:
        httpx.delete(f"{OXIGRAPH}/store", params={"graph": graph})
    # Acme is typed with Supplier, which Acme points to: both connected.
    assert orphans == {"Lonely", "Nobody"}
