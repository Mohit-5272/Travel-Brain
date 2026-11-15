# syntax=docker/dockerfile:1.7

###############################################################################
# Stage 1: Build React frontend
###############################################################################
FROM node:20-slim AS frontend-builder

WORKDIR /build/client

# Install client dependencies first (cached layer)
COPY client/package.json client/package-lock.json ./
RUN npm ci --ignore-scripts

# Copy client source and build
COPY client/ ./
RUN npm run build
# Output: /build/client/dist


###############################################################################
# Stage 2: Install Python dependencies via uv
###############################################################################
FROM python:3.11-slim-bookworm AS python-builder

# Copy uv directly from its official image — no pip round-trip needed
COPY --from=ghcr.io/astral-sh/uv:0.9.17 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependency layer — only lock files copied here so this layer is reused
# on every build where dependencies have not changed.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev


###############################################################################
# Stage 3: Runtime — Node.js + Python in one slim image
###############################################################################
FROM node:20-slim AS runtime

# Install Python 3.11, curl (healthcheck), and clean up apt lists
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3.11 \
        python3.11-venv \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Copy uv + uvx so Express can call `uv run python run_agent.py`
COPY --from=ghcr.io/astral-sh/uv:0.9.17 /uv /uvx /bin/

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
    NODE_ENV=production \
    NODE_PORT=5000

WORKDIR /app

# Copy the pre-built Python venv from the python-builder stage
COPY --from=python-builder --chown=app:app /app/.venv /app/.venv

# The aviationstack MCP server is launched at runtime with `uvx aviationstack-mcp`.
# Pre-installing it here means the first flight request is instant, and the
# container works even if outbound PyPI access is blocked.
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
COPY --chown=app:app run_agent.py  ./
COPY --chown=app:app check_config.py ./
COPY --chown=app:app pyproject.toml uv.lock ./

# Copy the pre-built React frontend into client/dist
# Express serves this as static files in production
COPY --from=frontend-builder --chown=app:app /build/client/dist ./client/dist/

USER app

# Express.js listens on NODE_PORT (default 5000).
# Render overrides PORT — see server/index.js which reads NODE_PORT || PORT.
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl --fail --silent http://127.0.0.1:${NODE_PORT:-5000}/health || exit 1

CMD ["node", "server/index.js"]
