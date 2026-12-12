"""Ready-made meals router — stubs until the implementation lands.

TODO(#56): the contract has these operations already. Each answers 501 until the implementation PR replaces this file
with the real routes. They sit on the api_v1 router like every route, so without a token they answer 401.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, status

from app.services.errors import not_implemented

router = APIRouter(prefix="/freezer-meals", tags=["FreezerMeals"])

FreezerMealId = Annotated[UUID, Path(alias="freezerMealId")]


@router.get("", operation_id="listFreezerMeals")
async def list_freezer_meals() -> None:
    raise not_implemented()


@router.post("", operation_id="createFreezerMeal", status_code=status.HTTP_201_CREATED)
async def create_freezer_meal() -> None:
    raise not_implemented()


@router.put("/{freezerMealId}", operation_id="updateFreezerMeal")
async def update_freezer_meal(meal_id: FreezerMealId) -> None:
    raise not_implemented()


@router.delete("/{freezerMealId}", operation_id="deleteFreezerMeal", status_code=status.HTTP_204_NO_CONTENT)
async def delete_freezer_meal(meal_id: FreezerMealId) -> None:
    raise not_implemented()
