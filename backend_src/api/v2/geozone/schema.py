from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

from backend_src.models.enum import GeoZoneActivityMode, GeoZoneActivitySource, GeoZoneType
from backend_src.models.model import ActivityTime, GeoZone
from backend_src.integrations.pansa import HeightRule
from backend_src.integrations.pansa.rules import OPEN_CATEGORY_MAX_M
from backend_src.api.shared_schemas import BoundingBox, Coordinate, FeatureProperties, GeoJson


