# OLAF — Demo agents

Standalone agents that connect to a running OLAF MCP server and build, curate, merge or query ontologies autonomously, with an LLM called through [LiteLLM](https://docs.litellm.ai/). Typical order: build, then curate (reasoning agent), then query. To combine two ontologies, merge them, then curate the result.

| Agent | Description |
|-------|-------------|
| [`olaf_building_agent`](olaf_building_agent/) | Reads Qdrant chunks and builds an OWL/RDFS ontology |
| [`olaf_reasoning_agent`](olaf_reasoning_agent/) | Curates a built ontology: merges duplicates, has the LLM fix each problem the reasoner and integrity checks report (from its axioms and source text), declares disjoint siblings, then reviews and materializes the reasoner's inferences |
| [`olaf_merging_agent`](olaf_merging_agent/) | Merges two ontologies into a new one: aligns them (candidate pairs by semantic similarity or same name, judged by the LLM: equivalent, narrower, broader), merges the equivalent entities and links the others, and writes the alignment as an SSSOM file |
| [`olaf_searching_agent`](olaf_searching_agent/) | Answers natural-language questions over an ontology: searches with read-only OLAF tools, generates and runs SPARQL, cites source chunks |

## Common setup

1. Start the OLAF server in SSE mode (see *Deployment* in the [root README](../README.md#deployment)) and, optionally, load the seeds your agents will use (see [Loading seeds](../README.md#loading-seeds)).
2. Install each agent's dependencies (Python 3.11+), from its own directory:

   ```bash
   cd demos/olaf_building_agent
   pip install -r requirements.txt
   cp config.example.toml config.toml   # then edit config.toml
   ```

3. Provide the LLM key. The agents do not read `.env` files: export the variables (`ANTHROPIC_API_KEY`, `OLAF_AUTH_TOKEN`…) in the shell that runs them, e.g. from the repository's template — `cp .env.example .env` at the repository root, fill it in, then `set -a; source ../../.env; set +a` from the agent's directory.
4. Run `python agent.py` (options: `--config <path>`, `--log-level DEBUG|INFO|WARNING`).

Each `config.example.toml` lists the essential keys first; the others are commented out under `# ── Advanced (defaults shown) ──` with their default value. Every `requirements.txt` pins `litellm` and `mcp` to their current major version.

The agents connect to OLAF over SSE only and do not import the `olaf` package. Code they all need — the LLM call with retries, the tool-calling loop, context pruning, session setup, logging — lives in [`agent_common.py`](agent_common.py), next to them: run each agent from its own directory, it finds the module there.

## LLM provider (`[litellm]`)

The `[litellm]` section is the same for every agent. `model` takes any LiteLLM model string, prefixed with the provider; the default is `anthropic/claude-sonnet-4-6`:

| Provider  | Model string                       | API key env var     |
|-----------|------------------------------------|---------------------|
| Anthropic | `anthropic/claude-sonnet-4-6`      | `ANTHROPIC_API_KEY` |
| OpenAI    | `openai/gpt-5`                     | `OPENAI_API_KEY`    |
| Azure     | `azure/<deployment-name>`          | `AZURE_API_KEY`, `AZURE_API_BASE` |
| Ollama    | `ollama/qwen3`                     | *(none; `OLLAMA_API_BASE` if non-default)* |

**OpenAI-compatible providers** (Scaleway, vLLM…): prefix the model with `openai/`, set `api_base`, and set `api_key_env` to the **name** of the environment variable holding the key — the key itself stays out of the config:

```toml
[litellm]
model       = "openai/llama-3.3-70b-instruct"   # a model of the provider's catalogue that supports tool calling
api_base    = "https://api.scaleway.ai/v1"
api_key_env = "SCW_SECRET_KEY"
```

**Retries and rate limits.** When the provider answers HTTP 429 (e.g. a tokens-per-minute quota), the call is retried after 15 s, 30 s, then 60 s, up to `rate_limit_retries` times (default 6). If it keeps happening, reduce the work per call (e.g. the building agent's `batch_size`) and `max_tokens` (some providers count the requested maximum against the quota). Timeouts, connection errors (including a provider error reporting a dropped connection) and 5xx answers are retried after 10 s, up to `transient_retries` times (default 2). So is an HTTP 400 in which the provider could not parse the model's own output, typically a tool call whose JSON arguments were cut off: each retry raises the temperature and adds a penalty on repeated tokens, since the same input at temperature 0 would give the same output. If timeouts keep coming back, the model is too slow for the work asked per call: raise `timeout` (default 120 s per call), or use a faster model.

**Tool-calling loop safeguards.** Within a task, an identical tool call (same tool, same arguments) is refused after two occurrences, with a message telling the model to move on: some models otherwise re-issue the same call until `max_iterations`. A reply cut off at `max_tokens` without a tool call (e.g. a model writing the ontology as Turtle text) is discarded and the model is told to use the tools. If the model still produces invalid tool calls after every retry, the task ends as on `max_iterations`: what it already added is kept, and the run goes on. Tool arguments encoded twice as JSON, as some models do, are accepted.

The agents call `litellm.completion` in a worker thread rather than `litellm.acompletion`, which some LiteLLM versions mishandle with the Anthropic provider.

## Server authentication

If the OLAF server requires a token (`OLAF_AUTH_TOKEN`, see [Security](../README.md#security)), set `auth_token_env` in the agent's `[olaf]` section to the **name** of the environment variable holding it — like `api_key_env` for the LLM key, the token itself stays out of the config — and the agent sends it as `Authorization: Bearer <token>`:

```toml
[olaf]
url            = "http://localhost:8000/sse"
auth_token_env = "OLAF_AUTH_TOKEN"
```

See each agent's `README.md` for how it works, its configuration and its output.
