from __future__ import annotations
from pydantic import BaseModel, EmailStr, Field, ConfigDict, computed_field, model_validator
from typing import Any, Optional, Union
from datetime import date, datetime

from backend_src.models.enum import (
    DroneCategory, FlyingPrivileges, MissionFlightGoal, MissionStatus, OperationalCategory, UserActivity,
    VerificationDocumentType, VerificationRequestStatus
)
from backend_src.models.model import Checkin, Mission, VerificationRequest
from backend_src.api.shared_schemas import FeatureProperties, StoredPhoneNumber
from backend_src.dronepark import MAX_TAKE_OFF_MASS_G
from backend_src.storage import CATALOG_BUCKET, GENERIC_PHOTO_KEY, public_url


class PilotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    first_name: Optional[str]
    last_name: Optional[str]

    email: EmailStr
    phone_number: Optional[str]
    pilot_number: Optional[str]

    show_to_public: bool = Field(description="[Could have] Whether the profile is visible in public")
    activity: Optional[UserActivity] = Field(description="[Could have] Pilot's occupation/hobby")
    flight_time: int = Field(description="Total flight time")

    created_at: datetime


class PilotUpdate(BaseModel):
    """Partial update: a field can be left out, but not set to null."""

    phone_number: StoredPhoneNumber = Field(default=None, description="Pilot's contact, a check-in shows it")
    show_to_public: bool = Field(default=None, description="Whether the profile should be visible publicly")


class PilotPublicRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    first_name: Optional[str]
    last_name: Optional[str]

    activity: Optional[UserActivity]
    flight_time: int


class OrganizerDocumentRead(BaseModel):
    document_type: VerificationDocumentType
    size: int = Field(description="Bytes")
    uploaded_at: datetime
    url: str = Field(description="Presigned download link, valid for 5 minutes")


class PrivilegeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flying_privilege: FlyingPrivileges
    expires_at: Optional[date] = Field(description="Last day the privilege is valid, null means no expiry")


class DroneModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    manufacturer: str
    model_name: str
    category: OperationalCategory
    is_model_verified: bool = Field(description="False for a model the pilot typed in, until a moderator checks it")

    speed: int = Field(description="Metres per second")
    mtom: int = Field(description="Maximum take-off mass in grams")
    max_height: int = Field(description="Metres")
    max_range: int = Field(description="Metres")

    photo_path: Optional[str] = Field(None, exclude=True)

    @computed_field(description="Public photo address, served without signing, the generic drone photo while the model has none")
    @property
    def photo_url(self) -> str:
        return public_url(CATALOG_BUCKET, self.photo_path or GENERIC_PHOTO_KEY)


class DroneRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    serial_number: str
    category: DroneCategory

    is_drone_modified: bool
    mtom_override: Optional[int] = Field(description="Take-off mass in grams that replaces the model's one")
    flight_time: int

    model: DroneModelRead


class CustomDroneModel(BaseModel):
    """A model missing from the catalog, every value from its official specification; a moderator checks it later."""

    model_config = ConfigDict(str_strip_whitespace=True)

    manufacturer: str = Field(min_length=1, max_length=255)
    model_name: str = Field(min_length=1, max_length=255)
    speed: int = Field(gt=0, description="Metres per second")
    mtom: int = Field(ge=1, le=MAX_TAKE_OFF_MASS_G, description="Maximum take-off mass in grams")
    max_height: int = Field(gt=0, description="Metres")
    max_range: int = Field(gt=0, description="Metres")


class DroneCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    model_id: Optional[int] = Field(None, ge=1, description="Model from GET /drone-models. Excludes custom_model")
    custom_model: Optional[CustomDroneModel] = Field(None, description="The pilot's own model when it is not listed. Excludes model_id")
    serial_number: str = Field(min_length=1, max_length=255, description="Unique among all drones, case is ignored")
    category: DroneCategory = Field(description="Class mark from the drone's label, pb for a privately built drone")

    is_drone_modified: bool = Field(False, description="The drone was changed, e.g. a heavier battery, so it weighs differently")
    mtom_override: Optional[int] = Field(
        None, ge=1, le=MAX_TAKE_OFF_MASS_G, description="Actual take-off mass in grams, required exactly when the drone is modified",
    )

    @model_validator(mode="after")
    def validate_drone(self) -> "DroneCreate":
        if (self.model_id is None) == (self.custom_model is None):
            raise ValueError("Pass either model_id or custom_model")

        if self.category is DroneCategory.UNKNOWN:
            raise ValueError("Unknown drone class")

        if self.is_drone_modified != (self.mtom_override is not None):
            raise ValueError("A modified drone needs mtom_override, an unmodified one must not have it")

        return self


class DroneUpdate(BaseModel):
    """Only the passed fields change; switching is_drone_modified off clears mtom_override."""

    model_config = ConfigDict(str_strip_whitespace=True)

    model_id: Optional[int] = Field(None, ge=1, description="Model from GET /drone-models. Excludes custom_model")
    custom_model: Optional[CustomDroneModel] = Field(None, description="The pilot's own model when it is not listed. Excludes model_id")
    serial_number: Optional[str] = Field(None, min_length=1, max_length=255, description="Unique among all drones, case is ignored")
    category: Optional[DroneCategory] = Field(None, description="Class mark from the drone's label, pb for a privately built drone")

    is_drone_modified: Optional[bool] = None
    mtom_override: Optional[int] = Field(
        None, ge=1, le=MAX_TAKE_OFF_MASS_G, description="Actual take-off mass in grams, required exactly when the drone is modified",
    )

    @model_validator(mode="after")
    def validate_drone(self) -> "DroneUpdate":
        if self.model_id is not None and self.custom_model is not None:
            raise ValueError("Pass either model_id or custom_model")

        if self.category is DroneCategory.UNKNOWN:
            raise ValueError("Unknown drone class")

        for field in ("serial_number", "category", "is_drone_modified"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")

        return self


class FlightProperties(FeatureProperties):
    id: int
    drone_id: int
    flying_privilege: FlyingPrivileges
    flight_goal: Optional[MissionFlightGoal]
    description: Optional[str]
    status: MissionStatus
    country_tag: str

    height: int = Field(description="Metres above ground")
    range: int = Field(description="Metres from the home point")
    starts_at: datetime
    ends_at: datetime
    time: int = Field(description="Seconds")
    created_at: datetime

    @staticmethod
    def common_fields(flight: Union[Mission, Checkin]) -> dict[str, Any]:
        return {
            "id": flight.id,
            "drone_id": flight.drone_id,
            "flying_privilege": flight.flying_privilege,
            "flight_goal": flight.flight_goal,
            "description": flight.description,
            "status": flight.status,
            "country_tag": flight.country.country_tag,
            "height": flight.height,
            "range": flight.range,
            "starts_at": flight.starts_at,
            "ends_at": flight.ends_at,
            "time": flight.time,
            "created_at": flight.created_at,
        }


class PilotMissionProperties(FlightProperties):
    external_id: Optional[str] = Field(description="Number of the mission at PANSA")
    decision_reason: Optional[str] = Field(description="Why PANSA rejected the mission, null unless rejected")
    category: OperationalCategory
    spotter_first_name: Optional[str]
    spotter_last_name: Optional[str]
    spotter_phone: Optional[str]

    @classmethod
    def from_mission(cls, mission: Mission) -> PilotMissionProperties:
        return cls(
            **cls.common_fields(mission),
            external_id=mission.external_id,
            decision_reason=mission.decision_reason,
            category=mission.category,
            spotter_first_name=mission.spotter_first_name,
            spotter_last_name=mission.spotter_last_name,
            spotter_phone=mission.spotter_phone,
        )


class PilotCheckinProperties(FlightProperties):
    mission_id: Optional[int]

    @classmethod
    def from_checkin(cls, checkin: Checkin) -> PilotCheckinProperties:
        return cls(**cls.common_fields(checkin), mission_id=checkin.mission_id)


class PilotVerificationRequestRead(BaseModel):
    id: int
    status: VerificationRequestStatus
    document_types: list[VerificationDocumentType] = Field(
        description="Documents what chosen to review for moderator"
    )
    reason: Optional[str] = Field(description="Why the moderator rejected the request")
    created_at: datetime
    verified_at: Optional[datetime] = Field(description="When the moderator approved or rejected the request")

    @classmethod
    def from_request(cls, request: VerificationRequest) -> PilotVerificationRequestRead:
        return cls(
            id=request.id,
            status=request.status,
            document_types=[document.document_type for document in request.verification_document],
            reason=request.reason,
            created_at=request.created_at,
            verified_at=request.verified_at,
        )
