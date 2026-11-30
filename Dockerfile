# FleetSense MCP server in a container.
#   docker build -t fleetsense .
#   docker run -i --rm -v fleetsense-state:/state fleetsense          # stdio MCP server
# MCP client config: command "docker", args ["run","-i","--rm","-v","fleetsense-state:/state","fleetsense"]
FROM python:3.13-slim

# uv, copied from its official image (pin a version tag here for fully repeatable builds)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# 1. Dependencies first (cached layer): exact versions from uv.lock, no dev tools
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

# 2. The project itself
COPY src ./src
COPY kb ./kb
COPY scripts ./scripts
RUN uv sync --locked --no-dev

# 3. Build the demo world and the model at image build time (reproducible from the seeds)
RUN uv run --no-sync python -m fleetsense.simulate --out data --seed 42 \
 && uv run --no-sync python -m fleetsense.simulate --out data_seed7 --seed 7 \
 && uv run --no-sync python scripts/run_step2.py --data data --tag dev \
 && uv run --no-sync python scripts/run_step2.py --data data_seed7 --tag test \
 && uv run --no-sync python scripts/train_rootcause.py \
 && rm -rf data/telemetry.parquet reports

# Tickets and the audit log go to /state: mount a volume to keep them between runs
VOLUME ["/state"]
ENTRYPOINT ["uv", "run", "--no-sync", "python", "-m", "fleetsense.server"]
CMD ["--data", "data_seed7", "--as-of", "2026-10-14", "--state", "/state"]
