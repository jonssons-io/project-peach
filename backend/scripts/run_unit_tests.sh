#!/usr/bin/env bash
# Unit tests: no database or running API needed.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_ROOT"
./scripts/generate-models.sh
uv run pytest tests/unit -v "$@"
