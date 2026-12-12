"""Protein families router — thin HTTP layer delegating to ProteinFamilyService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.generated.models import ProteinFamily
from app.household import CurrentHousehold
from app.request_bodies import ProteinFamilyBody
from app.services.deps import get_protein_family_service
from app.services.protein_families import ProteinFamilyService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/protein-families", tags=["ProteinFamilies"])

Service = Annotated[ProteinFamilyService, Depends(get_protein_family_service)]
ProteinFamilyId = Annotated[UUID, Path(alias="proteinFamilyId")]


@router.get("", operation_id="listProteinFamilies", response_model=list[ProteinFamily])
async def list_protein_families(household: CurrentHousehold, service: Service) -> list[ProteinFamily]:
    return await service.list(household)


@router.post(
    "",
    operation_id="createProteinFamily",
    response_model=ProteinFamily,
    status_code=status.HTTP_201_CREATED,
)
async def create_protein_family(
    body: ProteinFamilyBody, household: CurrentHousehold, service: Service
) -> ProteinFamily:
    family = await service.create(household, body)
    logger.info("createProteinFamily | household=%s id=%s", household.id, family.id)
    return family


@router.put("/{proteinFamilyId}", operation_id="updateProteinFamily", response_model=ProteinFamily)
async def update_protein_family(
    protein_family_id: ProteinFamilyId,
    body: ProteinFamilyBody,
    household: CurrentHousehold,
    service: Service,
) -> ProteinFamily:
    family = await service.update(household, protein_family_id, body)
    logger.info("updateProteinFamily | household=%s id=%s", household.id, protein_family_id)
    return family


@router.delete(
    "/{proteinFamilyId}",
    operation_id="deleteProteinFamily",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_protein_family(
    protein_family_id: ProteinFamilyId, household: CurrentHousehold, service: Service
) -> Response:
    await service.delete(household, protein_family_id)
    logger.info("deleteProteinFamily | household=%s id=%s", household.id, protein_family_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
