FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY analytics ./analytics
COPY wows ./wows
COPY dashboard ./dashboard
RUN pip install .

# data/ and secrets/ are mounted as volumes (see docker-compose.yml)
ENV RW_DATA_DIR=/app/data RW_SECRETS_DIR=/app/secrets
