FROM python:3.12-slim

# uv バイナリをマルチステージでコピーする
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /usr/local/bin/

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app --home-dir /app app \
    && mkdir -p /data \
    && chown -R app:app /app /data

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    FASTMCP_CHECK_FOR_UPDATES=off \
    FASTMCP_SHOW_SERVER_BANNER=false

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-dev

# LICENSE は pyproject.toml の license-files が参照するため、ビルドに必要
COPY LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev && chown -R app:app /app

USER app

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request, os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"MCP_PORT\", \"8000\")}/health', timeout=3)"]

CMD ["patent_mcp"]
