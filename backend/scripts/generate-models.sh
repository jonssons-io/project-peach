#!/usr/bin/env bash
# Generate Pydantic v2 models from the OpenAPI contract.
# Usage: ./scripts/generate-models.sh [INPUT OUTPUT]
# With no arguments it reads openapi/peach.yaml and writes app/generated/models.py.
# Also run by the Dockerfile and the unit tests, so the flags live in one place.
#
# --strict-types int float bool: a request value of the wrong JSON type is a 422,
# as the contract says. Without it Pydantic accepts "20", 20.0 and true for an
# integer, "yes" and 1 for a boolean, and "2.5" and true for a number. A number
# still accepts a whole number such as 2. Strings and UUIDs stay as they are:
# Pydantic never turns a JSON number into a string, and UUIDs must still parse
# from their JSON string form.
#
# Dates: after generating, `date` is swapped for app.api_types.ApiDate, which
# takes only a "YYYY-MM-DD" string. Pydantic's own date also takes a Unix
# timestamp at midnight UTC, and --strict-types date would refuse every string,
# because FastAPI validates the parsed body as Python objects.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

INPUT="${1:-$PROJECT_ROOT/openapi/peach.yaml}"
OUTPUT="${2:-$PROJECT_ROOT/app/generated/models.py}"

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
    --strict-types int float bool \
    --collapse-root-models

if grep -Eq '^from datetime import (.*, )?date(,|$)' "$OUTPUT" \
    && ! grep -Fxq 'from datetime import date' "$OUTPUT"; then
    echo "generate-models.sh: unexpected datetime import, can't swap in ApiDate" >&2
    exit 1
fi
sed -i 's/^from datetime import date$/from app.api_types import ApiDate as date/' "$OUTPUT"

echo "Generated models at $OUTPUT"
