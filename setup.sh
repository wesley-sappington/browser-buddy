#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

echo "=== BrowserBuddy Setup ==="

# Create venv if it doesn't exist
if [ ! -d ".venv" ]; then
    echo "[1/3] Creating virtual environment..."
    python3 -m venv .venv
else
    echo "[1/3] Virtual environment already exists."
fi

echo "[2/3] Installing Python dependencies..."
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt

echo "[3/3] Making scripts executable..."
chmod +x bb

echo ""
echo "Setup complete. To start BrowserBuddy:"
echo "  .venv/bin/python server.py"
echo ""
echo "Then control the browser with:"
echo "  ./bb navigate 'https://example.com'"
echo "  ./bb screenshot"
echo "  ./bb --help"
