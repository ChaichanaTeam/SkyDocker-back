from typing import Annotated, Optional

from fastapi import APIRouter, Query
from redis_fastapi import AsyncRedisDep

from backend_src.api.dependencies import AsyncDBDep, CountryQuery, StorageDep
from . import service
from . import docs


router = APIRouter(prefix="/geo-zone", tags=["geo-zone"])

_StateId = Annotated[Optional[str], Query(max_length=64, pattern="^[0-9a-f]+$")]


@router.get("/", **docs.GEOZONE_BASELINE)
async def geozone_baseline(
    country: CountryQuery, redis: AsyncRedisDep, storage: StorageDep, db: AsyncDBDep,
    geometry_state_id: _StateId = None, activity_state_id: _StateId = None,
):
    return await service.geozone_state(country, geometry_state_id, activity_state_id, redis, storage, db)


@router.get("/{zone_id}", **docs.GEOZONE_DETAILS)
async def geozone_details(zone_id: int, db: AsyncDBDep):
    return await service.geozone_details(zone_id, db)
