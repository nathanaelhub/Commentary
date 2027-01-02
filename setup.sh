#!/bin/bash
# setup.sh: set up a development environment. Needs uv (https://docs.astral.sh/uv/).
#   bash setup.sh
set -euo pipefail
cd "$(dirname "$0")"

uv sync --locked

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env. The invented game and the tests need no keys."
fi

echo "Done. Try: uv run python -m src.app"
