"""Pydantic request and response schemas (single source of truth for OpenAPI)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import (
    BookingStatus,
    ChargerStatus,
    ConnectorType,
    FaultCategory,
    FaultStatus,
    UserRole,
)


# -----------------------------------------------------------------------------
# Auth & Vehicles
# -----------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    phone: str | None = Field(default=None, max_length=30)


class LoginRequest(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: str
    phone: str | None
    role: UserRole
    reporter_trust_score: float
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class VehicleCreateRequest(BaseModel):
    model_name: str = Field(..., min_length=2, max_length=120)
    connector_type: ConnectorType
    battery_kwh: float = Field(..., gt=0, le=300)
    max_charge_kw: float = Field(..., gt=0, le=500)


class VehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    model_name: str
    connector_type: ConnectorType
    battery_kwh: float
    max_charge_kw: float
    created_at: datetime


# -----------------------------------------------------------------------------
# Stations, Chargers & Wait Time
# -----------------------------------------------------------------------------
class WaitTimeBreakdown(BaseModel):
    connector_type: str
    compatible_chargers: int
    available_now: int
    active_sessions: int
    queued_bookings: int
    estimated_wait_minutes: int
    confidence: str  # HIGH | MEDIUM | LOW
    basis: str


class StationWaitTimeResponse(BaseModel):
    station_id: str
    station_name: str
    min_wait_minutes: int | None
    generated_at: datetime
    by_connector: list[WaitTimeBreakdown]


class ChargerSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    station_id: str
    label: str
    connector_type: ConnectorType
    max_kw: float
    status: ChargerStatus
    price_per_kwh: float
    last_heartbeat_at: datetime | None
    open_fault_count: int = 0


class StationPinResponse(BaseModel):
    id: str
    name: str
    operator_name: str
    address: str
    latitude: float
    longitude: float
    geohash_5: str
    distance_km: float | None = None
    reliability_score: float
    pin_color: str  # GREEN | AMBER | RED | GREY
    available_count: int
    total_count: int
    faulty_count: int
    min_wait_minutes: int | None
    connector_types: list[str]
    max_kw: float


class FaultReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    charger_id: str
    category: FaultCategory
    description: str | None
    photo_url: str | None
    is_verified: bool
    status: FaultStatus
    confirm_votes: int
    fixed_votes: int
    created_at: datetime


class StationDetailResponse(BaseModel):
    id: str
    name: str
    operator_name: str
    address: str
    latitude: float
    longitude: float
    geohash_5: str
    reliability_score: float
    amenities: list[str]
    chargers: list[ChargerSummaryResponse]
    wait_time: StationWaitTimeResponse
    recent_faults: list[FaultReportSummary]


class TimeSlotItem(BaseModel):
    start_time: datetime
    end_time: datetime
    available: bool
    reason: str | None = None


class ChargerSlotsResponse(BaseModel):
    charger_id: str
    charger_status: ChargerStatus
    date: str
    slot_duration_minutes: int
    slots: list[TimeSlotItem]


class HeartbeatRequest(BaseModel):
    status: ChargerStatus
    current_soc: float | None = Field(default=None, ge=0, le=100)
    target_soc: float | None = Field(default=None, gt=0, le=100)
    energy_kwh: float | None = Field(default=None, ge=0)
    reason: str | None = None


# -----------------------------------------------------------------------------
# Bookings
# -----------------------------------------------------------------------------
class BookingHoldRequest(BaseModel):
    charger_id: str
    start_time: datetime
    end_time: datetime

    @model_validator(mode="after")
    def validate_window(self) -> BookingHoldRequest:
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        duration = (self.end_time - self.start_time).total_seconds() / 60
        if duration < 15 or duration > 240:
            raise ValueError("slot duration must be between 15 and 240 minutes")
        return self


class BookingResponse(BaseModel):
    id: str
    user_id: str
    charger_id: str
    station_id: str
    station_name: str
    charger_label: str
    connector_type: str
    start_time: datetime
    end_time: datetime
    status: BookingStatus
    hold_expires_at: datetime | None
    checkin_code: str
    created_at: datetime
    updated_at: datetime


class CheckinRequest(BaseModel):
    checkin_code: str | None = None
    start_soc: float | None = Field(default=25.0, ge=0, le=100)
    target_soc: float | None = Field(default=80.0, gt=0, le=100)


class CheckinResponse(BaseModel):
    booking: BookingResponse
    session_id: str
    estimated_end_at: datetime


# -----------------------------------------------------------------------------
# Fault Reports
# -----------------------------------------------------------------------------
class PresignUploadRequest(BaseModel):
    filename: str = Field(..., min_length=3, max_length=120)
    content_type: str = Field(default="image/jpeg")


class PresignUploadResponse(BaseModel):
    upload_url: str
    public_url: str
    expires_in_seconds: int = 300


class FaultReportCreateRequest(BaseModel):
    category: FaultCategory
    description: str | None = Field(default=None, max_length=500)
    photo_url: str | None = Field(default=None, max_length=500)


class FaultReportResponse(BaseModel):
    report: FaultReportSummary
    charger_status: ChargerStatus
    station_reliability_score: float
    impacted_booking_count: int
    message: str


class FaultVerifyRequest(BaseModel):
    vote: str = Field(..., pattern="^(CONFIRM_BROKEN|MARK_FIXED)$")


class FaultVerifyResponse(BaseModel):
    report: FaultReportSummary
    charger_status: ChargerStatus
    station_reliability_score: float
    message: str
