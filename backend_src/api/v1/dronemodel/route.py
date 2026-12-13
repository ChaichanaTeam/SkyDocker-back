from fastapi import APIRouter, Request, status
from redis_fastapi import AsyncRedisDep

from backend_src.api.dependencies import AsyncDBDep, CurrentModerator, CurrentPilot, StorageDep
from .schema import DroneModelCreate, ModelCorrection, ModelReplacement
from . import docs
from . import service


router = APIRouter(prefix="/drone-models", **docs.ROUTER)


@router.get("/", **docs.GET_CATALOG)
async def get_catalog(pilot: CurrentPilot, db: AsyncDBDep):
    return await service.get_catalog(db)


@router.get("/catalog", **docs.MODERATOR_CATALOG)
async def get_moderator_catalog(moderator: CurrentModerator, db: AsyncDBDep):
    return await service.get_catalog(db)


@router.post("/", status_code=status.HTTP_201_CREATED, **docs.CREATE)
async def create(data: DroneModelCreate, moderator: CurrentModerator, db: AsyncDBDep):
    return await service.create(data, db)


@router.get("/unverified", **docs.LIST_UNVERIFIED)
async def list_unverified(moderator: CurrentModerator, db: AsyncDBDep):
    return await service.list_unverified(db)


@router.post("/{model_id}/approve", **docs.APPROVE)
async def approve(model_id: int, correction: ModelCorrection, moderator: CurrentModerator, db: AsyncDBDep, redis: AsyncRedisDep):
    return await service.approve(model_id, correction, moderator, db, redis)


@router.post("/{model_id}/replace", **docs.REPLACE)
async def replace(model_id: int, replacement: ModelReplacement, moderator: CurrentModerator, db: AsyncDBDep, redis: AsyncRedisDep):
    return await service.replace(model_id, replacement, moderator, db, redis)


# The photo is read from the request by hand: a declared File() is parsed before auth
@router.put("/{model_id}/photo", **docs.SET_PHOTO)
async def set_photo(model_id: int, request: Request, moderator: CurrentModerator, db: AsyncDBDep, storage: StorageDep):
    return await service.set_photo(model_id, request, db, storage)


@router.delete("/{model_id}/photo", status_code=status.HTTP_204_NO_CONTENT, **docs.DELETE_PHOTO)
async def delete_photo(model_id: int, moderator: CurrentModerator, db: AsyncDBDep, storage: StorageDep):
    await service.delete_photo(model_id, db, storage)


@router.delete("/{model_id}", **docs.DELETE)
async def delete(model_id: int, moderator: CurrentModerator, db: AsyncDBDep, storage: StorageDep):
    return await service.delete(model_id, db, storage)
