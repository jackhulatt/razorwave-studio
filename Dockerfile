FROM python:3.12-slim

# Install exactly the versions in uv.lock, so the VPS runs the same DuckDB as your PC
# (a database file copied between them must be readable by both).
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY analytics ./analytics
COPY wows ./wows
COPY dashboard ./dashboard
COPY .streamlit/config.toml ./.streamlit/config.toml
COPY streamui/web/fonts/InterVariable.ttf streamui/web/fonts/MontserratVariable.ttf streamui/web/fonts/OFL-Inter.txt streamui/web/fonts/OFL-Montserrat.txt ./streamui/web/fonts/
RUN mkdir -p /app/studio/copy && chown 10001:10001 /app/studio

# data/ and secrets/ are mounted as volumes (see docker-compose.yml)
ENV RW_DATA_DIR=/app/data RW_SECRETS_DIR=/app/secrets
ARG STUDIO_REVISION
ENV RW_STUDIO_REVISION=${STUDIO_REVISION}
