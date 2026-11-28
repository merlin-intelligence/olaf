# Contributing to OLAF

Thanks for your interest in OLAF! Bug reports, fixes and improvements are welcome.

## Development setup

Requires Python 3.11+, and for the reasoner (`ontology_check`, `ontology_infer`) Java 11+.

```bash
git clone https://github.com/merlin-intelligence/olaf.git
cd olaf
python -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
cp config.example.toml config.toml   # point it at your Oxigraph and Qdrant
```

Oxigraph and Qdrant can run locally with Docker, e.g. `docker compose up -d oxigraph` and
`docker run -p 6333:6333 qdrant/qdrant`. Start the server with `MCP_TRANSPORT=sse olaf` (`olaf --help` lists the CLI commands).

## Tests and linting

```bash
pytest
ruff check .
```

Please make sure both pass before opening a pull request, and add tests for new behaviour.

The unit tests need no running service. Tests against a real Oxigraph (SPARQL built by
`OntologyStore`) are skipped unless you point them at one; each works in a throwaway graph:

```bash
OLAF_TEST_OXIGRAPH=http://localhost:7878 pytest tests/test_oxigraph_integration.py
```

## Pull requests

- Keep changes focused: one fix or feature per pull request.
- Update the documentation when you change a tool's behaviour or a setting: `README.md` (tool reference, configuration, CLI), the `config.example.toml` files, and the demo READMEs if an agent is affected.
- The demo agents in `demos/` are standalone: they talk to OLAF over MCP only and must not import the `olaf` package.
- Never commit secrets (`config.toml`, `.env`, API keys).

## Reporting issues

Open an issue on GitHub with the steps to reproduce, the expected and actual behaviour, and the
relevant server log (`docker compose logs olaf`). For security issues, please use GitHub's private vulnerability
reporting (Security tab → "Report a vulnerability") rather than opening a public issue.
