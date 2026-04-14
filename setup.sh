#!/bin/bash
# setup.sh — one-shot dev environment setup for Commentary.
#   bash setup.sh
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "Creating virtualenv..."
  python3 -m venv .venv
fi
source .venv/bin/activate

echo "Installing dependencies..."
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env — add your HUME/OPENAI/ANTHROPIC keys (demo mode needs none)."
fi

echo
echo "Done. Try it:"
echo "  source .venv/bin/activate"
echo "  python main.py --mode demo"
