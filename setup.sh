#!/bin/bash
# setup.sh — moves Commentary project into ~/opt/LU/GRAD ASSIST/
# Run this from wherever you saved the Commentary folder:
#   bash setup.sh

DEST=~/opt/LU/GRAD\ ASSIST/Commentary

if [ -d "$DEST" ]; then
  echo "Directory already exists at $DEST"
  echo "To overwrite, delete it first: rm -rf \"$DEST\""
  exit 1
fi

mkdir -p ~/opt/LU/GRAD\ ASSIST/
cp -r "$(dirname "$0")" "$DEST"
echo "Project installed at: $DEST"
echo ""
echo "Next steps:"
echo "  cd \"$DEST\""
echo "  cp .env.example .env"
echo "  pip install -r requirements.txt"
echo "  python main.py --log data/sample_game_log.json --mode demo"
echo "  streamlit run interfaces/app.py"
