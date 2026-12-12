"""
Field types the generated models use in place of Pydantic's own.

scripts/generate-models.sh swaps them in after generating, because datamodel-codegen has no flag that gives the
contract's rules.
"""

import re
from datetime import date, datetime
from typing import Annotated

from pydantic import BeforeValidator

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_date_only(value: object) -> object:
    """Let through a `YYYY-MM-DD` string, or a date built in code. Anything else is invalid."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and _ISO_DATE.fullmatch(value):
        return value
    raise ValueError("A date must be a YYYY-MM-DD string.")


ApiDate = Annotated[date, BeforeValidator(_iso_date_only)]
"""
A `format: date` field: only a `YYYY-MM-DD` string. Pydantic's own date also accepts a Unix timestamp at midnight UTC
(1797033600) and a midnight date-time string, and its strict date refuses strings, because FastAPI validates the
parsed body as Python objects rather than as JSON.
"""
