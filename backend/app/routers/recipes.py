"""Recipes router — thin HTTP layer delegating to RecipeService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.generated.models import Recipe
from app.household import CurrentHousehold
from app.request_bodies import RecipeBody
from app.services.deps import get_recipe_service
from app.services.recipes import RecipeService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/recipes", tags=["Recipes"])

Service = Annotated[RecipeService, Depends(get_recipe_service)]
RecipeId = Annotated[UUID, Path(alias="recipeId")]


@router.get("", operation_id="listRecipes", response_model=list[Recipe])
async def list_recipes(household: CurrentHousehold, service: Service) -> list[Recipe]:
    return await service.list(household)


@router.post("", operation_id="createRecipe", response_model=Recipe, status_code=status.HTTP_201_CREATED)
async def create_recipe(body: RecipeBody, household: CurrentHousehold, service: Service) -> Recipe:
    recipe = await service.create(household, body)
    logger.info("createRecipe | household=%s id=%s", household.id, recipe.id)
    return recipe


@router.get("/{recipeId}", operation_id="getRecipe", response_model=Recipe)
async def get_recipe(recipe_id: RecipeId, household: CurrentHousehold, service: Service) -> Recipe:
    return await service.get(household, recipe_id)


@router.put("/{recipeId}", operation_id="updateRecipe", response_model=Recipe)
async def update_recipe(recipe_id: RecipeId, body: RecipeBody, household: CurrentHousehold, service: Service) -> Recipe:
    recipe = await service.update(household, recipe_id, body)
    logger.info("updateRecipe | household=%s id=%s", household.id, recipe_id)
    return recipe


@router.delete(
    "/{recipeId}",
    operation_id="deleteRecipe",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_recipe(recipe_id: RecipeId, household: CurrentHousehold, service: Service) -> Response:
    await service.delete(household, recipe_id)
    logger.info("deleteRecipe | household=%s id=%s", household.id, recipe_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
