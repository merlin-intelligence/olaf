# olaf_searching_agent

Conversational agent that answers natural-language questions over an OLAF ontology. It searches the ontology with the OLAF MCP tools, writes and runs SPARQL queries when a question needs them, reads the source chunks to back up its answer, and replies in natural language.

## Architecture

```
question ──▶ agent.py ──SSE──▶ OLAF MCP server ──SPARQL──▶ Oxigraph (ontology)
                │                               ──HTTP────▶ Qdrant (chunks + concept vectors)
LiteLLM ──API──▶ Claude / OpenAI / Ollama
                │
answer   ◀──────┘
```

For each question the agent runs a tool loop, capped at `max_iterations` rounds:

1. **Locate** the entities in the question with `concept_search` and `concept_semantic_search`, plus `property_search` and `property_semantic_search` for relations.
2. **Explore** around them with `concept_get` and `relation_search`.
3. **Query** with `sparql_query` when the question needs lists, counts, joins, hierarchies or paths. The LLM writes the SPARQL; when a query fails or returns nothing, it reads the error and tries a corrected version.
4. **Ground** the answer by following provenance (`urn:olaf:extractedFrom`) back to the chunks and reading them with `chunk_read_batch`. Triples inferred by the reasoner (materialized by [`olaf_reasoning_agent`](../olaf_reasoning_agent/), marked `<urn:olaf:inferredBy>`) have no source chunk: when an answer rests on one, the agent says it is inferred and cites the chunks of the asserted facts it follows from.
5. **Answer** in the language of the question, citing concepts and chunks (`[chunk <id>, doc <doc_id>]`).

The conversation is kept between questions, so follow-ups such as "and which of those are in France?" work. To keep the context small, tool results older than the last `keep_recent_turns` LLM turns are cut to a short preview; the LLM re-runs a tool if it needs the full result again.

### Read-only access

The agent shows the LLM only the 18 read-only OLAF tools: `chunk_list`, `chunk_read`, `chunk_read_batch`, `concept_list`, `concept_get`, `concept_search`, `concept_semantic_search`, `property_get`, `property_search`, `property_semantic_search`, `relation_search`, `relation_sources`, `seed_list`, `seed_term_get`, `ontology_list`, `ontology_summary`, `ontology_export` and `sparql_query`. If the LLM calls any other tool, the agent refuses the call. `sparql_query` refuses updates on its own (only `SELECT` / `ASK` / `CONSTRUCT` / `DESCRIBE`), and Oxigraph's `/query` endpoint cannot run them anyway.

## Prerequisites

- An OLAF MCP server running in SSE mode (see [Deployment](../../README.md#deployment) in the root README)
- An ontology built with [`olaf_building_agent`](../olaf_building_agent/) (or any OLAF ontology with `source_chunk_id`s), so that source chunks are linked
- An API key for your LLM. SPARQL generation works much better with a strong model (Claude Sonnet or GPT-5 class).

## Setup

```bash
cd demos/olaf_searching_agent
pip install -r requirements.txt
cp config.example.toml config.toml   # then edit config.toml
export ANTHROPIC_API_KEY=...         # or source the repository's .env (see demos/README.md)
```

## Configuration (`config.toml`)

The essential keys of [`config.example.toml`](config.example.toml):

```toml
[olaf]
url         = "http://localhost:8000/sse"   # OLAF MCP server (SSE endpoint)
ontology_id = "demo"                        # ontology to search — it must exist
collection  = "chunks"                      # Qdrant collection it was built from, to read source chunks
# seed_ids  = ["schema-org", "my-domain"]   # seeds to use, by id (omit: every loaded seed; []: none)
# auth_token_env = "OLAF_AUTH_TOKEN"        # if the server requires a token (see demos/README.md)

[litellm]
model = "anthropic/claude-sonnet-4-6"       # writing correct SPARQL benefits from a strong model

[agent]
show_sparql = true   # print every generated SPARQL query (stderr); also --show-sparql / --no-show-sparql
```

`config.example.toml` also lists, commented out with their defaults, the advanced keys: `max_iterations` (20 LLM ↔ tool rounds per question, then it answers with what it has), `max_tool_result_chars` (20000), `keep_recent_turns` (4), `pruned_result_chars` (500) and `log_level`. For other LLM providers and retries, see [`demos/README.md`](../README.md#llm-provider-litellm).

## Running

```bash
python agent.py                                    # interactive session
python agent.py -q "Which organisations are mentioned as partners?"   # one question, then exit (--question)
python agent.py --no-show-sparql --log-level WARNING
python agent.py --config my.toml
```

The agent answers in the language of the question: you can ask in another language than the ontology's labels, it searches with terms in the ontology's language.

In the interactive session, `/reset` starts a new conversation and `exit` (or Ctrl-D) quits.

Tool calls and generated SPARQL go to stderr. The answer goes to stdout:

```
11:32:01 INFO     Connecting to OLAF at http://localhost:8000/sse
11:32:01 INFO     Active ontology: demo
11:32:01 INFO     Chunk collection: chunks (120/120 processed)
11:32:01 INFO     Seeds: schema-org, my-domain
11:32:01 INFO     Loaded 18 read-only OLAF tools.
OLAF searching agent — ask a question ('/reset' to start over, 'exit' to quit).

> Which organisations are mentioned as partners?
11:32:03 INFO     Tool call: concept_search(query='partner')
11:32:03 INFO     Tool call: concept_semantic_search(query='partner organization')
11:32:06 INFO     Tool call: sparql_query(query='PREFIX rdfs: <…> SELECT ?org ?label WHERE { GRAPH…')
┌── SPARQL ──────────────────────────────────────────────────
│ PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
│ SELECT DISTINCT ?org ?label WHERE {
│   GRAPH <urn:olaf:demo> { ?org <http://olaf.local/ontology#isPartnerOf> ?x . … }
│ }
└────────────────────────────────────────────────────────────
11:32:09 INFO     Tool call: chunk_read_batch(chunk_ids="['0001b051-4dde-41f0-b713-d37b87391b31', …]")

Three organisations are mentioned as partners: …
```

## The `sparql_query` tool

`sparql_query` is a regular OLAF tool: any MCP client can use it. Its input is `query` plus an optional `limit` (100 rows by default, 1000 at most). What it returns depends on the query form:

| Query form | Result |
|---|---|
| `SELECT` | `{form, variables, rows, row_count, truncated}` |
| `ASK` | `{form, boolean}` |
| `CONSTRUCT` / `DESCRIBE` | `{form, turtle, truncated}` |

There is no implicit default graph: queries must target `GRAPH <urn:olaf:{ontology_id}>` or the seed graphs `urn:olaf:seed:*`. Federated `SERVICE` clauses are rejected. Note that a query can read **every** graph in the store — all ontologies and seeds, not only the session's — so sessions are not isolated for reads. When Oxigraph rejects a query, its syntax error is passed back as is, so the LLM can fix the query.
