"""Fault reporting, presigned upload stub, and community/operator triage routes."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ChargerStatus, FaultReport, User
from app.schemas import (
    FaultReportCreateRequest,
    FaultReportResponse,
    FaultReportSummary,
    FaultVerifyRequest,
    FaultVerifyResponse,
    PresignUploadRequest,
    PresignUploadResponse,
)
from app.security import get_current_user
from app.services.fault_service import submit_fault_report, verify_fault_report

router = APIRouter(prefix="/api/v1", tags=["Fault Reporting"])


@router.post("/uploads/presign", response_model=PresignUploadResponse)
def create_presigned_upload(
    payload: PresignUploadRequest,
    _current_user: User = Depends(get_current_user),
) -> PresignUploadResponse:
    """Stub for S3/R2/GCS presigned URL generation for fault photos."""
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", payload.filename)
    key = f"faults/{uuid.uuid4().hex}_{safe_name}"
    return PresignUploadResponse(
        upload_url=f"https://storage.evfinder.local/upload/{key}?content_type={payload.content_type}",
        public_url=f"https://cdn.evfinder.local/{key}",
        expires_in_seconds=300,
    )


@router.post(
    "/chargers/{charger_id}/fault-reports",
    response_model=FaultReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def report_fault(
    charger_id: str,
    payload: FaultReportCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FaultReportResponse:
    report, charger, impacted_bookings, message = submit_fault_report(
        db,
        charger_id=charger_id,
        user=current_user,
        category=payload.category.value,
        description=payload.description,
        photo_url=payload.photo_url,
    )
    return FaultReportResponse(
        report=FaultReportSummary.model_validate(report),
        charger_status=ChargerStatus(charger.status),
        station_reliability_score=charger.station.reliability_score,
        impacted_booking_count=impacted_bookings,
        message=message,
    )


@router.get("/chargers/{charger_id}/fault-reports", response_model=list[FaultReportSummary])
def list_charger_fault_reports(
    charger_id: str,
    db: Session = Depends(get_db),
) -> list[FaultReportSummary]:
    rows = (
        db.execute(
            select(FaultReport)
            .where(FaultReport.charger_id == charger_id)
            .order_by(FaultReport.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [FaultReportSummary.model_validate(r) for r in rows]


@router.post("/fault-reports/{report_id}/verify", response_model=FaultVerifyResponse)
def verify_report(
    report_id: str,
    payload: FaultVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FaultVerifyResponse:
    report, charger, message = verify_fault_report(
        db,
        report_id=report_id,
        user=current_user,
        vote=payload.vote,
    )
    return FaultVerifyResponse(
        report=FaultReportSummary.model_validate(report),
        charger_status=ChargerStatus(charger.status),
        station_reliability_score=charger.station.reliability_score,
        message=message,
    )
