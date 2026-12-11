"""Names the household types in: store categories and ingredients."""

from fastapi import HTTPException, status


def clean_name(name: str) -> str:
    """The name without leading or trailing whitespace. A name that is blank after that is 422."""
    cleaned = name.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The name must not be blank.")
    return cleaned
