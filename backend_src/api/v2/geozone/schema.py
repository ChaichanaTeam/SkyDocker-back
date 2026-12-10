from enum import StrEnum
from typing import Optional

from pydantic import BaseModel, Field


class LayerStatus(StrEnum):
    UP_TO_DATE = "up_to_date"
    DIFF = "diff"
    FULL = "full"


class GeometryLink(BaseModel):
    state_id: str = Field(description="Current geometry version, send it back as `geometry_state_id`")
    status: LayerStatus = Field(
        description="`up_to_date`: keep the stored zones; `diff`: apply the diff at `url`; `full`: replace them with `url`"
    )
    url: Optional[str] = Field(description="Download link, null when up to date")


class ActivityLink(BaseModel):
    state_id: str = Field(description="Current activity version, send it back as `activity_state_id`")
    geometry_state_id: str = Field(description="Geometry version the windows were built for")
    status: LayerStatus = Field(description="`up_to_date` or `full`, the activity layer has no diffs")
    url: Optional[str] = Field(description="Download link, null when up to date")


class GeozoneStateResponse(BaseModel):
    country: str
    geometry: GeometryLink
    activity: ActivityLink
    expires_in: int = Field(description="Seconds the download links stay valid")


class GeozoneDetails(BaseModel):
    id: int
    tag: str
    description_pl: Optional[str]
    description_en: Optional[str]
    contact: Optional[str]
