FROM node:26-alpine AS panel
WORKDIR /srv
COPY panel/package.json panel/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY panel .
RUN npm run build

FROM python:3.13-slim
WORKDIR /srv
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv export --locked --no-dev --no-hashes -o requisitos.txt -q \
    && uv pip install --system --no-cache -r requisitos.txt
COPY vigia vigia
COPY demo demo
# Compose monta el suyo encima. Se copia para que, al cambiarlo, `up --build` recree el contenedor.
COPY vigia.toml .
COPY --from=panel /srv/dist panel/dist

RUN useradd --create-home vigia
USER vigia
EXPOSE 8080
CMD ["uvicorn", "vigia.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
