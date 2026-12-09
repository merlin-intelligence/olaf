# olaf_building_agent

Autonomous agent that reads text chunks from Qdrant and builds an OWL/RDFS ontology using OLAF MCP tools and LiteLLM.

## Architecture

```
agent.py  ──SSE──▶  OLAF MCP server  ──SPARQL──▶  Oxigraph (RDF)
                                      ──HTTP───▶  Qdrant (chunks)
LiteLLM   ──API──▶  Claude / OpenAI / Ollama
```

The code drives the pipeline; the LLM does the ontology work through OLAF tool calls. Each batch below is a **fresh LLM conversation**, so the prompt size depends on `batch_size`, not on how far the build has gone — which keeps token usage per call bounded (and within provider rate limits).

1. **Extraction** — pending chunks are processed by batches of `batch_size`. Each batch gets the chunk texts, each with its `source_chunk_id`, plus a digest: the current ontology's classes, properties and individuals, so the LLM reuses them instead of re-creating them, and — from the seeds selected by `[olaf] seed_ids` (all loaded seeds if omitted) — the seed terms closest in meaning to the batch's chunks (semantic search with each chunk's text, `digest_seed_terms`) and the seeds' general classes, those with several subclasses (`digest_seed_parents`), candidate parents of new classes. Once the LLM is done (and, with `requirements_check`, once it has checked the batch's competency questions, see below), the pipeline marks the chunks processed: an interrupted run resumes where it stopped.

   **Seeds.** Unless `seed_ids = []`, the pipeline sets `include_seeds=true` on the LLM's four search tools, whatever the LLM passes. The prompt applies the usual reuse rules (see [Reusing seed terms](../../README.md#reusing-seed-terms) in the root README): a seed term with the same meaning is reused under its own URI (`seed_reuse`), not copied into a local one; a narrower notion becomes a local subclass of the seed term — after asking what kind of thing the new class is, reading the seed term with `seed_term_get`, and passing the is-a test (is *every* instance of the class an instance of the seed class?); a specific named organisation, state or programme becomes an individual of the seed class. Without a definition or a clear context, nothing is linked: a missing parent can be added later, a wrong `rdfs:subClassOf` propagates to every inference.
2. **Export** — the ontology is written to `export_path`.

Curation is not done here: run [`olaf_reasoning_agent`](../olaf_reasoning_agent/) on the ontology once it is built — it merges duplicates, repairs logical problems, adds disjointness and materializes inferences. Set its own `export_path` to export the curated version.

Within a batch, the LLM loops on tool calls until it replies with a plain-text summary (at most `max_iterations` rounds); older tool results are pruned from its context as it goes.

## Prerequisites

- An OLAF MCP server running in SSE mode (see [Deployment](../../README.md#deployment) in the root README)
- A Qdrant collection holding the chunks to process (see [Preparing your chunk collection](../../README.md#preparing-your-chunk-collection))
- Optionally, seeds loaded in OLAF (see [Loading seeds](../../README.md#loading-seeds))
- An LLM API key (Anthropic, OpenAI, etc.)

## Setup

```bash
cd demos/olaf_building_agent
pip install -r requirements.txt
cp config.example.toml config.toml   # then edit config.toml
export ANTHROPIC_API_KEY=...         # or source the repository's .env (see demos/README.md)
```

## Configuration (`config.toml`)

The essential keys of [`config.example.toml`](config.example.toml):

```toml
[olaf]
url           = "http://localhost:8000/sse"     # OLAF MCP server (SSE endpoint)
ontology_id   = "demo"                          # created if it does not exist
ontology_name = "Demo Ontology"
base_uri      = "http://olaf.local/ontology#"   # namespace of generated URIs (on creation)
collection    = "chunks"                        # Qdrant collection holding the chunks to process
# seed_ids    = ["schema-org", "my-domain"]     # seeds to use, by id (omit: every loaded seed; []: none)
# auth_token_env = "OLAF_AUTH_TOKEN"            # if the server requires a token (see demos/README.md)

[litellm]
model = "anthropic/claude-sonnet-4-6"

[agent]
batch_size  = 5                       # chunks per batch (3–8 is usually good)
max_batches = 0                       # stop after N batches (0 = all pending chunks)
export_path = "ontology_output.ttl"   # Turtle export at the end of the run (omit: none)
```

`config.example.toml` also lists, commented out with their defaults, the advanced keys: `[olaf.field_mapping]` (payload field names, if the collection differs from the server's), the `[litellm]` options (`max_tokens`, `temperature`, `timeout`, retries, `api_base` / `api_key_env`), and the digest sizes (`digest_max_entries`, `digest_seed_terms`, `digest_seed_parents`), loop and context limits (`max_iterations`, `max_tool_result_chars`, `keep_recent_turns`, `pruned_result_chars`, `max_history_turns`) and `log_level`.

Three optional keys change what is extracted. `profile` is `"domain"` (default: a reusable model of the domain) or `"application"` (the knowledge graph of the documents: every fact of the text, about its specific entities). `modelling_rules_path` points to a file of modelling rules that replaces the default content rules of the system prompt. `requirements_path` points to competency questions per chunk (`{"<doc_id>": {"<chunk_index>": ["question", ...]}}`, a question possibly `{"question": ..., "answer": ...}`), given to the LLM with the chunk's text; with `requirements_check = true`, each batch is followed by a task in which the LLM checks with SPARQL that the ontology answers them, and completes it otherwise. In a run without seeds (`seed_ids = []`), the seed tools and the seed part of the prompt are left out. For other LLM providers, rate limits and retries, see [`demos/README.md`](../README.md#llm-provider-litellm).

The seed ids are examples: load your own reference ontologies first with `olaf load-seed`, or leave `seed_ids` out.

## Running

```bash
python agent.py                       # uses config.toml in the current directory
python agent.py --config my.toml
python agent.py --log-level DEBUG
```

The agent logs each step and tool call to stderr:
```
11:32:01 INFO     Connecting to OLAF at http://localhost:8000/sse
11:32:01 INFO     Active ontology: demo (created)
11:32:01 INFO     Chunk collection: chunks (0/120 processed)
11:32:01 INFO     Seeds: schema-org, my-domain
11:32:01 INFO     [batch 1] iteration 1
11:32:05 INFO     Tool call: concept_create(label='Supply Chain', definition='…', source_chunk_id='…')
11:32:40 INFO     [batch 1] done: Added 6 classes, 3 properties…
11:32:40 INFO     Batch 1 done — chunks 5/120 processed, 6 classes, 3 object properties, 0 individuals.
…
12:01:13 INFO     Ontology exported to ontology_output.ttl
12:01:13 INFO     Finished — 84 classes, 41 object properties, 0 datatype properties, 23 individuals; chunks 120/120 processed. Next: run olaf_reasoning_agent to curate the ontology.
```

To try a configuration on a small sample, set `max_batches` (e.g. `2`); the remaining chunks stay pending for a later run. To rebuild from scratch, use a new `ontology_id` (chunk statuses are tracked per ontology, so all chunks are pending for it), or drop the existing ontology together with its chunk statuses (below).

## Export and deletion

At the end of the run, the ontology is exported as Turtle to `[agent] export_path` (overwritten on each run). An MCP client can export it at any time with `ontology_export`.

To delete an ontology — its Oxigraph graph and its Qdrant semantic index — use the OLAF CLI rather than a manual `DROP GRAPH`, which would leave the index behind:

```bash
olaf drop <ontology_id> --collection chunks   # --collection also clears its status fields from those chunks
```

`olaf reset-chunks --ontology <id> [--collection NAME]` only marks the chunks as pending again, keeping the ontology. In Docker, see [Running the CLI in Docker](../../README.md#running-the-cli-in-docker).

## Notes

**Labels and URIs** — Class labels should be space-separated words (`"Supply Chain"`, not `"SupplyChain"` or `"supply_chain"`): the server derives the URI by capitalizing each word, so `"Supply Chain"` → `SupplyChain`, but `"SupplyChain"` → `Supplychain` (see *URI generation* under [Architecture](../../README.md#architecture) in the root README).
