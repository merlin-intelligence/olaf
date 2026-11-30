"""Input validation guarding the SPARQL strings built by OntologyStore."""
import jsonschema
import pytest

from olaf.ontology import (
    CHUNK_ID_PATTERN,
    LANG_TAG_PATTERN,
    _check_uri,
    _chunk_uri,
    _esc,
    _has_service_clause,
    _lang,
    _query_form,
)

INJECTIONS = [
    "en . } } ; DROP ALL ; INSERT DATA { GRAPH <urn:x> { <urn:a> <urn:b> <urn:c>",
    "x> } } ; DROP ALL ; INSERT DATA { GRAPH <g> { <a> <b> <c",
    "en\n",
    "",
    "12 ",
]


@pytest.mark.parametrize("tag", ["en", "fr", "fr-CA", "zh-Hant-TW", "de-1996"])
def test_lang_accepts_bcp47(tag):
    assert _lang(tag) == tag
    jsonschema.validate(tag, {"type": "string", "pattern": LANG_TAG_PATTERN})


@pytest.mark.parametrize("tag", INJECTIONS + ["en_US", "toolongtag"])
def test_lang_rejects_invalid(tag):
    with pytest.raises(ValueError):
        _lang(tag)


@pytest.mark.parametrize("chunk_id", [
    "0", "42", 42, "550e8400-e29b-41d4-a716-446655440000", "550E8400E29B41D4A716446655440000",
])
def test_chunk_uri_accepts_point_ids(chunk_id):
    assert _chunk_uri(chunk_id) == f"urn:olaf:chunk:{chunk_id}"


@pytest.mark.parametrize("chunk_id", INJECTIONS + ["../etc", "abc", "-1"])
def test_chunk_uri_rejects_invalid(chunk_id):
    with pytest.raises(ValueError):
        _chunk_uri(chunk_id)


def test_schema_patterns_reject_injections():
    for pattern in (LANG_TAG_PATTERN, CHUNK_ID_PATTERN):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(INJECTIONS[0], {"type": "string", "pattern": pattern})


@pytest.mark.parametrize("uri", ["http://ex.org/a> } ; DROP ALL ; <b", "http://ex.org/a b", 'http://e/"x'])
def test_check_uri_rejects_breakout(uri):
    with pytest.raises(ValueError):
        _check_uri(uri)


def test_esc_escapes_literal_breakout():
    assert _esc('a" } ; DROP ALL ; "\\\n') == 'a\\" } ; DROP ALL ; \\"\\\\\\n'


@pytest.mark.parametrize("query, expected", [
    ("SELECT * WHERE { ?s ?p ?o }", "SELECT"),
    ("PREFIX ex: <http://ex.org/>\n# comment\nASK { ?s ?p ?o }", "ASK"),
    ("DROP ALL", "DROP"),
    ("PREFIX ex: <http://ex.org/> INSERT DATA { ex:a ex:b ex:c }", "INSERT"),
])
def test_query_form(query, expected):
    assert _query_form(query) == expected


@pytest.mark.parametrize("query, expected", [
    ("SELECT * WHERE { SERVICE <http://internal/sparql> { ?s ?p ?o } }", True),
    ("select * { service silent <http://x> {} }", True),
    ('SELECT * WHERE { ?s rdfs:label "customer service" }', False),
    ("SELECT * WHERE { ?s ?p '''a\nSERVICE b''' }", False),
    ("SELECT * WHERE { ?s <http://ex.org/SERVICE> ?o } # SERVICE", False),
])
def test_service_clause_detection(query, expected):
    assert _has_service_clause(query) is expected
