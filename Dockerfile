# The web console, built into static files.
FROM node:22-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --ignore-scripts
COPY web ./
RUN npm run build

# The server and its packages.
FROM python:3.12-slim AS server
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /app/server
COPY server/pyproject.toml server/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY server/src ./src
RUN uv sync --locked --no-dev

# What runs: Python, the server and the built files, without Node or uv.
FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home agenteller && install -d -o agenteller -g agenteller /data
COPY --from=server /app/server /app/server
COPY --from=web /app/web/build /app/web/build
ENV PATH=/app/server/.venv/bin:$PATH XDG_CONFIG_HOME=/data PYTHONDONTWRITEBYTECODE=1
USER agenteller
VOLUME /data
EXPOSE 8420 8443
ENTRYPOINT ["agenteller", "--host", "0.0.0.0"]
CMD ["--port", "8420", "--device-port", "8443"]
