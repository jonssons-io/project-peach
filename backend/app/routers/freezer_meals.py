"""Ready-made meals router — thin HTTP layer delegating to FreezerMealService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.generated.models import FreezerMeal, FreezerMealGroup, FreezerMealInput
from app.household import CurrentHousehold
from app.services.deps import get_freezer_meal_service
from app.services.freezer_meals import FreezerMealService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/freezer-meals", tags=["FreezerMeals"])

Service = Annotated[FreezerMealService, Depends(get_freezer_meal_service)]
FreezerMealId = Annotated[UUID, Path(alias="freezerMealId")]

# The body has no names to trim, so the generated FreezerMealInput is taken as it is (see app/request_bodies.py).


@router.get("", operation_id="listFreezerMeals", response_model=list[FreezerMealGroup])
async def list_freezer_meals(household: CurrentHousehold, service: Service) -> list[FreezerMealGroup]:
    return await service.list(household)


@router.post("", operation_id="createFreezerMeal", response_model=FreezerMeal, status_code=status.HTTP_201_CREATED)
async def create_freezer_meal(body: FreezerMealInput, household: CurrentHousehold, service: Service) -> FreezerMeal:
    meal = await service.create(household, body)
    logger.info("createFreezerMeal | household=%s id=%s", household.id, meal.id)
    return meal


@router.put("/{freezerMealId}", operation_id="updateFreezerMeal", response_model=FreezerMeal)
async def update_freezer_meal(
    meal_id: FreezerMealId, body: FreezerMealInput, household: CurrentHousehold, service: Service
) -> FreezerMeal:
    meal = await service.update(household, meal_id, body)
    logger.info("updateFreezerMeal | household=%s id=%s", household.id, meal_id)
    return meal


@router.delete(
    "/{freezerMealId}",
    operation_id="deleteFreezerMeal",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_freezer_meal(meal_id: FreezerMealId, household: CurrentHousehold, service: Service) -> Response:
    await service.delete(household, meal_id)
    logger.info("deleteFreezerMeal | household=%s id=%s", household.id, meal_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
