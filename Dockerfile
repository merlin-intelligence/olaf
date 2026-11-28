FROM python:3.12-slim

WORKDIR /app

# Java runtime for the Pellet reasoner (ontology_check, ontology_infer).
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jre-headless \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/

RUN pip install --no-cache-dir .

# Run as an unprivileged user. Embedding models are downloaded to /models on first
# start — mount a volume on it to keep them across restarts (see docker-compose.yml).
RUN useradd --create-home --uid 1000 olaf && mkdir /models && chown olaf /models
USER olaf
ENV FASTEMBED_CACHE_PATH=/models

# SSE transport. MCP_HOST defaults to 127.0.0.1 (use --network host, as in
# docker-compose.yml); set MCP_HOST=0.0.0.0 only together with OLAF_AUTH_TOKEN.
ENV MCP_TRANSPORT=sse
ENV MCP_PORT=8000

EXPOSE 8000

CMD ["olaf"]
