from fastapi import APIRouter

from backend_src.api.dependencies import AsyncDBDep, CountryQuery, CoordinateQuery, CurrentPilot
from . import service
from . import docs


router = APIRouter(prefix="/geo-zone", tags=["geo-zone"])


@router.get("/", **docs.GEOZONE_BASELINE)
async def geozone_baseline(country: CountryQuery, pilot: CurrentPilot, db: AsyncDBDep):
    return await service.geozone_baseline(country, db)
