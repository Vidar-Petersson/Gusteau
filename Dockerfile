# Gusteau as a container image: the command line, the web page and the weekly run.
# CI builds it for 64-bit PCs and 64-bit Raspberry Pis (see .github/workflows/ci.yml);
# compose.yaml runs it. The choices are explained in docs/decisions/0011-docker.md.

# --- build: install Gusteau and its locked dependencies into /app/.venv -------------------
FROM python:3.14-slim-trixie AS build
COPY --from=astral/uv:0.11.32 /uv /usr/local/bin/uv
# Compile to bytecode now, so that a start on a slow Pi does not have to; use the image's
# own Python; and copy files, since uv's cache is on another file system.
ENV UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_NO_CACHE=1
WORKDIR /app
# Dependencies first: this layer is reused as long as the lock file is unchanged.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# --- final image: Python and the finished environment, without uv or the source tree ------
FROM python:3.14-slim-trixie
LABEL org.opencontainers.image.title="gusteau" \
      org.opencontainers.image.description="An AI meal planner that builds a weekly plan from local supermarket offers." \
      org.opencontainers.image.source="https://github.com/Vidar-Petersson/Gusteau" \
      org.opencontainers.image.licenses="MIT"
WORKDIR /app
RUN useradd --uid 1000 --create-home gusteau \
    && install --directory --owner=gusteau --group=gusteau data
COPY --from=build /app/.venv ./.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER gusteau
# Settings (.env) and the database (data/) are never part of the image: mount them.
ENTRYPOINT ["gusteau"]
CMD ["--help"]
