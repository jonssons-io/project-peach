#!/usr/bin/env bash
# Generate Pydantic v2 models from the OpenAPI contract.
# Usage: ./scripts/generate-models.sh
# Also run by the Dockerfile, so the flags live in one place.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

INPUT="$PROJECT_ROOT/openapi/peach.yaml"
OUTPUT="$PROJECT_ROOT/app/generated/models.py"

mkdir -p "$(dirname "$OUTPUT")"

echo "Generating Pydantic models from $INPUT ..."
uv run datamodel-codegen \
    --input "$INPUT" \
    --input-file-type openapi \
    --output "$OUTPUT" \
    --output-model-type pydantic_v2.BaseModel \
    --target-python-version 3.12 \
    --use-standard-collections \
    --use-union-operator \
    --field-constraints \
    --snake-case-field \
    --capitalise-enum-members \
    --use-annotated \
    --collapse-root-models

echo "Generated models at $OUTPUT"
