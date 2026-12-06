import math
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Callable, Iterator, Optional

import httpx
from shapely.geometry import mapping

from backend_src.api.exceptions import APIExceptions
from backend_src.api.v1.geozone.elevation import ground_elevation
from backend_src.db import Queries, AsyncDBSession
from backend_src.api.shared_schemas import Coordinate, GeoJson, GeoFeature
from backend_src.integrations.pansa import height_rule
from backend_src.models import ActivityTime, Country, GeoZone
from backend_src import sync
from .constants import FEET_PER_METRE, MAP_HEIGHT_MARGIN_M

async def geozone_baseline(country: Country, db: AsyncDBSession):
    return