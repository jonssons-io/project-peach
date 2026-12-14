"""The answers that carry `unusedBought` (#80)."""

from __future__ import annotations

from pydantic import BaseModel

from app.generated.models import UnusedBought


def attach[T: BaseModel](model: type[T], value: BaseModel, unused: UnusedBought | None = None) -> T:
    """`value` as the answer `model` (its schema plus `unusedBought`). TODO(#80): `unused` is always None until the
    implementation, which has the services hand the warning back."""
    data = value.model_dump(by_alias=True, mode="json")
    data["unusedBought"] = None if unused is None else unused.model_dump(by_alias=True, mode="json")
    return model.model_validate(data)
