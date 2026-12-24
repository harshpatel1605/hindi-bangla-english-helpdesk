#!/usr/bin/env bash
set -euo pipefail

echo "==> Creating virtual environment (.venv)..."
python3 -m venv .venv

echo "==> Installing dependencies..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt

echo "==> Training & evaluating trilingual classifiers..."
.venv/bin/python -m scripts.train_and_eval

echo "==> Seeding database with sample agents and tickets..."
.venv/bin/python -m scripts.seed_demo

echo "==> Running test suite..."
.venv/bin/python -m pytest -q

echo ""
echo "Install complete! Start the helpdesk with:"
echo "  .venv/bin/python -m uvicorn app.main:app --reload"
