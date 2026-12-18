# syntax=docker/dockerfile:1.7

###############################################################################
# Stage 1: Build React frontend
###############################################################################
FROM node:22-bookworm-slim AS frontend-builder

WORKDIR /build/client

# Install client dependencies first (cached layer)
COPY client/package.json client/package-lock.json ./
RUN npm ci --include=dev

# Copy client source and build
COPY client/ ./
RUN npm run build
# Output: /build/client/dist


###############################################################################
# Shared interpreter paths keep virtualenv symlinks valid in the runtime.
###############################################################################
FROM node:22-bookworm-slim AS python-base

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3.11 python3.11-venv curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy uv directly from its official image — no pip round-trip needed
COPY --from=ghcr.io/astral-sh/uv:0.9.17 /uv /uvx /bin/

FROM python-base AS python-builder
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependency layer — only lock files copied here so this layer is reused
# on every build where dependencies have not changed.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --python /usr/bin/python3.11 --frozen --no-install-project --no-dev


###############################################################################
# Stage 3: Runtime — Node.js + Python in one slim image
###############################################################################
FROM python-base AS runtime

# Run as a non-root user for security.
# The Python MCP child processes inherit this user too.
RUN groupadd --system --gid 1001 app \
    && useradd --system --uid 1001 --gid app --create-home app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # Point uv to the pre-built venv
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:/home/app/.local/bin:$PATH" \
    UV_CACHE_DIR=/home/app/.cache/uv \
    UV_TOOL_DIR=/home/app/.local/share/uv/tools \
    # Express.js binds to 0.0.0.0 inside the container
    HOST=0.0.0.0 \
    CACHE_ENABLED=false \
    NODE_ENV=production

WORKDIR /app

# Copy the pre-built Python venv from the python-builder stage
COPY --from=python-builder --chown=app:app /app/.venv /app/.venv

# The aviationstack MCP server is launched at runtime with `uvx aviationstack-mcp`.
# Warm the tool cache when available. The first flight request may still
# need network access if installation falls back to uvx.
# mcp<2 pin: aviationstack-mcp uses the v1 FastMCP API renamed in mcp 2.x.
# It requires Python >= 3.13, so uv provisions that interpreter for the tool
# environment only; the app itself still runs on 3.11.
USER app
RUN uv tool install --with "mcp<2" aviationstack-mcp \
    || echo "WARNING: could not pre-install aviationstack-mcp; uvx will fetch it on first use"

# Switch back to root briefly to install server Node.js deps
USER root

# Install Express server dependencies (production only)
COPY --chown=app:app server/package.json server/package-lock.json ./server/
RUN npm ci --prefix ./server --omit=dev

# Copy application source
COPY --chown=app:app server/       ./server/
COPY --chown=app:app src/          ./src/
COPY --chown=app:app client/src/utils/passports.json ./client/src/utils/passports.json
COPY --chown=app:app run_agent.py  ./
COPY --chown=app:app check_config.py ./
COPY --chown=app:app pyproject.toml uv.lock ./

# Copy the pre-built React frontend into client/dist
# Express serves this as static files in production
COPY --from=frontend-builder --chown=app:app /build/client/dist ./client/dist/

USER app

# Match Express precedence. Compose sets NODE_PORT and Render supplies PORT.
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl --fail --silent "http://127.0.0.1:${NODE_PORT:-${PORT:-5000}}/health" || exit 1

CMD ["node", "server/index.js"]
