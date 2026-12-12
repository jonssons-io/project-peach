"""Ingredients router — thin HTTP layer delegating to IngredientService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.generated.models import Ingredient
from app.household import CurrentHousehold
from app.request_bodies import IngredientBody
from app.services.deps import get_ingredient_service
from app.services.ingredients import IngredientService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ingredients", tags=["Ingredients"])

Service = Annotated[IngredientService, Depends(get_ingredient_service)]
IngredientId = Annotated[UUID, Path(alias="ingredientId")]


@router.get("", operation_id="listIngredients", response_model=list[Ingredient])
async def list_ingredients(household: CurrentHousehold, service: Service) -> list[Ingredient]:
    return await service.list(household)


@router.post("", operation_id="createIngredient", response_model=Ingredient, status_code=status.HTTP_201_CREATED)
async def create_ingredient(body: IngredientBody, household: CurrentHousehold, service: Service) -> Ingredient:
    ingredient = await service.create(household, body)
    logger.info("createIngredient | household=%s id=%s", household.id, ingredient.id)
    return ingredient


@router.put("/{ingredientId}", operation_id="updateIngredient", response_model=Ingredient)
async def update_ingredient(
    ingredient_id: IngredientId, body: IngredientBody, household: CurrentHousehold, service: Service
) -> Ingredient:
    ingredient = await service.update(household, ingredient_id, body)
    logger.info("updateIngredient | household=%s id=%s", household.id, ingredient_id)
    return ingredient


@router.delete(
    "/{ingredientId}",
    operation_id="deleteIngredient",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_ingredient(ingredient_id: IngredientId, household: CurrentHousehold, service: Service) -> Response:
    await service.delete(household, ingredient_id)
    logger.info("deleteIngredient | household=%s id=%s", household.id, ingredient_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
