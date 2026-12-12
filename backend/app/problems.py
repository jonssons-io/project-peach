"""Problem JSON (RFC 9457) error responses, using the contract's ProblemDetails schema."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from app.generated.models import ProblemCode, ProblemDetails

PROBLEM_JSON = "application/problem+json"


class ProblemError(HTTPException):
    """An HTTPException whose Problem JSON body also has a `code` (ProblemCode), the rule the request broke."""

    def __init__(self, status_code: int, detail: str, code: ProblemCode) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


def problem_response(
    status_code: int,
    detail: str,
    headers: dict[str, str] | None = None,
    code: ProblemCode | None = None,
) -> JSONResponse:
    """Build an `application/problem+json` response with `status`, `title`, `detail` and, if given, `code`."""
    body = ProblemDetails(status=status_code, title=HTTPStatus(status_code).phrase, detail=detail, code=code)
    return JSONResponse(
        status_code=status_code,
        # The contract's code is optional but not nullable, so an error without one leaves it out.
        content=body.model_dump(mode="json", exclude_none=True),
        media_type=PROBLEM_JSON,
        headers=headers,
    )


def _format_validation_fields(errors: list[dict[str, Any]]) -> list[str]:
    fields: list[str] = []
    for error in errors:
        loc = error.get("loc") or ()
        if not loc:
            continue
        parts = [str(part) for part in (loc[1:] if loc[0] == "body" else loc)]
        if parts:
            fields.append(".".join(parts))
    return list(dict.fromkeys(fields))


def validation_detail(errors: list[dict[str, Any]]) -> str:
    """A readable 422 detail naming the fields that failed validation."""
    fields = _format_validation_fields(errors)
    if not fields:
        return "Invalid request payload."
    if len(fields) == 1:
        return f"Invalid request: field {fields[0]} is missing or invalid."
    return f"Invalid request: fields {', '.join(fields)} are missing or invalid."
