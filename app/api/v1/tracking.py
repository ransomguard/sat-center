from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from typing import Optional, Tuple, Dict, Any

from app.core.database import get_db
from app.core.security import verify_beacon_secret
from app.models.event_log import EventLog, EventType
from app.models.user import User
from app.models.device import Device
from app.models.equipment import TrainingEquipment
from app.schemas.tracking import (
    TrackingPayloadBase,
    EmailPixelPayload,
    LinkClickPayload,
    FormSubmitPayload,
    DuckyBeaconPayload
)

router = APIRouter(prefix="/track", tags=["Tracking & Beacons"])


async def get_registered_equipment(token: str, db: AsyncSession) -> Tuple[bool, Optional[TrainingEquipment], Optional[str]]:
    """
    token을 받아 최상위 훈련 전용 장비(TrainingEquipment)만을 DB에서 검색하여 등록 여부를 검증합니다.
    (token은 더 이상 사용자 개인 기기 판단용이 아닌, 훈련 장비 구분 전용입니다.)
    반환: (is_registered, equipment_obj, equipment_name)
    """
    if not token:
        return False, None, None

    eq_res = await db.execute(
        select(TrainingEquipment).options(selectinload(TrainingEquipment.creator)).where(
            (TrainingEquipment.device_token == token) | (TrainingEquipment.serial_number == token)
        )
    )
    eq = eq_res.scalar_one_or_none()
    if eq:
        return True, eq, eq.equipment_name

    return False, None, None


async def resolve_target_user(
    request: Request,
    payload: Any,
    db: AsyncSession
) -> Tuple[Optional[int], str, Optional[str], str, Dict[str, Any]]:
    """
    훈련 장비의 요청 및 Body에서 대상 사용자(임직원)를 탐지/조율합니다.
    1. Body의 user_email 기반 검색 (미등록 이메일 시 user_status='unregistered' 기록)
    2. Body의 mac_or_serial 기반 타깃 기기(Device) 검색 (미등록 기기 시 user_status='unregistered' 기록)
    3. Request Header (X-User-Email, X-Target-User-Id) 기반 사용자 검색
    4. 미탐지 시 (None, "미지정 사용자", None, "unresolved", {"user_status": "unidentified"}) 반환
    """
    user_email = getattr(payload, "user_email", None)
    mac_or_serial = getattr(payload, "mac_or_serial", None)

    # 1. Body의 user_email 탐지
    if user_email:
        u_res = await db.execute(select(User).where(User.email == user_email))
        u = u_res.scalar_one_or_none()
        if u:
            return u.id, u.name, u.email, "payload_user_email", {"user_status": "registered", "user_position": u.position}
        else:
            return None, f"미등록 계정 ({user_email})", user_email, "unregistered_payload_email", {
                "user_status": "unregistered",
                "raw_email": user_email
            }

    # 2. Body의 mac_or_serial 기반 타깃 기기(Device) 소유자 매핑
    if mac_or_serial:
        dev_res = await db.execute(
            select(Device).options(selectinload(Device.user)).where(
                (Device.mac_or_serial == mac_or_serial) | (Device.device_token == mac_or_serial)
            )
        )
        dev = dev_res.scalar_one_or_none()
        if dev and dev.user:
            return (
                dev.user.id,
                dev.user.name,
                dev.user.email,
                "target_device_mac",
                {
                    "user_status": "registered",
                    "device_name": dev.device_name,
                    "os_info": dev.os_info,
                    "mac_or_serial": dev.mac_or_serial
                }
            )
        else:
            return (
                None,
                f"미등록 기기 ({mac_or_serial})",
                None,
                "unregistered_device_mac",
                {
                    "user_status": "unregistered",
                    "mac_or_serial": mac_or_serial
                }
            )

    # 3. Request Header 기반 사용자 탐지 (X-User-Email, X-Target-User-Email, X-User-Id)
    hdr_email = request.headers.get("x-user-email") or request.headers.get("x-target-user-email")
    if hdr_email:
        u_res = await db.execute(select(User).where(User.email == hdr_email))
        u = u_res.scalar_one_or_none()
        if u:
            return u.id, u.name, u.email, "request_header_email", {"user_status": "registered", "user_position": u.position}
        else:
            return None, f"미등록 계정 ({hdr_email})", hdr_email, "unregistered_request_header_email", {
                "user_status": "unregistered",
                "raw_email": hdr_email
            }

    hdr_user_id = request.headers.get("x-user-id") or request.headers.get("x-target-user-id")
    if hdr_user_id and hdr_user_id.isdigit():
        u_res = await db.execute(select(User).where(User.id == int(hdr_user_id)))
        u = u_res.scalar_one_or_none()
        if u:
            return u.id, u.name, u.email, "request_header_user_id", {"user_status": "registered", "user_position": u.position}

    return None, "미지정 사용자", None, "unresolved", {"user_status": "unidentified"}


@router.post("/pixel")
async def track_email_open(
    payload: EmailPixelPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    1. 피싱 이메일 개봉 트래킹 API (EmailPixelPayload 수신: token, is_simulation, user_email)
    """
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")

    token = payload.token
    is_registered, eq_obj, eq_name = await get_registered_equipment(token, db)

    if not payload.is_simulation and not is_registered:
        return {
            "status": "ignored",
            "recorded": False,
            "reason": "unregistered_equipment",
            "message": f"등록되지 않은 훈련 장비 토큰({token}) 요청이므로 수집 카운트 제외되었습니다.",
            "token": token
        }

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)

    payload_details = {
        "equipment_name": eq_name or "Test Simulation Equipment",
        "is_simulation": payload.is_simulation,
        "user_id": user_id,
        "user_name": user_name,
        "user_email": user_email,
        "detection_method": detection_method,
        **user_extra
    }

    event = EventLog(
        event_type=EventType.EMAIL_OPEN,
        token=token,
        user_id=user_id,
        is_simulation=payload.is_simulation,
        ip_address=client_ip,
        user_agent=user_agent,
        payload_details=payload_details
    )
    db.add(event)
    await db.commit()

    return {
        "status": "recorded",
        "recorded": True,
        "event_type": EventType.EMAIL_OPEN,
        "token": token,
        "equipment_name": eq_name or "Test Simulation Equipment",
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": payload.is_simulation,
        "message": f"피싱 이메일 개봉 감지 (사용자 탐지: {detection_method})"
    }


@router.post("/click")
async def track_link_click(
    payload: LinkClickPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    2. 피싱 링크 클릭 트래킹 API (LinkClickPayload 수신: token, is_simulation, user_email)
    """
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")

    token = payload.token
    is_registered, eq_obj, eq_name = await get_registered_equipment(token, db)

    if not payload.is_simulation and not is_registered:
        return {
            "status": "ignored",
            "recorded": False,
            "reason": "unregistered_equipment",
            "message": f"등록되지 않은 훈련 장비 토큰({token}) 요청이므로 수집 카운트 제외되었습니다.",
            "token": token
        }

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)

    payload_details = {
        "equipment_name": eq_name or "Test Simulation Equipment",
        "is_simulation": payload.is_simulation,
        "user_id": user_id,
        "user_name": user_name,
        "user_email": user_email,
        "detection_method": detection_method,
        **user_extra
    }

    event = EventLog(
        event_type=EventType.LINK_CLICK,
        token=token,
        user_id=user_id,
        is_simulation=payload.is_simulation,
        ip_address=client_ip,
        user_agent=user_agent,
        payload_details=payload_details
    )
    db.add(event)
    await db.commit()

    return {
        "status": "recorded",
        "recorded": True,
        "event_type": EventType.LINK_CLICK,
        "token": token,
        "equipment_name": eq_name or "Test Simulation Equipment",
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": payload.is_simulation,
        "message": f"피싱 링크 클릭 감지 (사용자 탐지: {detection_method})"
    }


@router.post("/submit")
async def track_form_submit(
    payload: FormSubmitPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    3. 피싱 폼 입력/제출 트래킹 API (FormSubmitPayload 수신: token, is_simulation, user_email)
    """
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")

    token = payload.token
    is_registered, eq_obj, eq_name = await get_registered_equipment(token, db)

    if not payload.is_simulation and not is_registered:
        return {
            "status": "ignored",
            "recorded": False,
            "reason": "unregistered_equipment",
            "message": f"등록되지 않은 훈련 장비 토큰({token}) 요청이므로 수집 카운트 제외되었습니다.",
            "token": token
        }

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)

    payload_details = {
        "equipment_name": eq_name or "Test Simulation Equipment",
        "is_simulation": payload.is_simulation,
        "status": "warning_credentials_submitted",
        "user_id": user_id,
        "user_name": user_name,
        "user_email": user_email,
        "detection_method": detection_method,
        **user_extra
    }

    event = EventLog(
        event_type=EventType.FORM_SUBMIT,
        token=token,
        user_id=user_id,
        is_simulation=payload.is_simulation,
        ip_address=client_ip,
        user_agent=user_agent,
        payload_details=payload_details
    )
    db.add(event)
    await db.commit()

    return {
        "status": "recorded",
        "recorded": True,
        "event_type": EventType.FORM_SUBMIT,
        "token": token,
        "equipment_name": eq_name or "Test Simulation Equipment",
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": payload.is_simulation,
        "message": f"피싱 폼 제출 감지 (사용자 탐지: {detection_method})"
    }


@router.post("/beacon")
async def track_ducky_beacon(
    payload: DuckyBeaconPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    4. 러버더키 / USB 훈련 비콘 수신 API (DuckyBeaconPayload 수신: token, is_simulation, mac_or_serial, user_email)
    """
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "RubberDuckyPayload")

    target_token = payload.token
    is_registered, eq_obj, eq_name = await get_registered_equipment(target_token, db)

    if not payload.is_simulation and not is_registered:
        return {
            "status": "ignored",
            "recorded": False,
            "reason": "unregistered_equipment",
            "message": f"등록되지 않은 훈련 장비 토큰({target_token}) 요청이므로 수집 카운트 제외되었습니다.",
            "token": target_token
        }

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)

    payload_details = {
        "ducky_id": target_token,
        "equipment_name": eq_name or target_token,
        "is_simulation": payload.is_simulation,
        "status": "usb_payload_executed",
        "user_id": user_id,
        "user_name": user_name,
        "user_email": user_email,
        "detection_method": detection_method,
        **user_extra
    }

    event = EventLog(
        event_type=EventType.DUCKY_BEACON,
        token=target_token,
        user_id=user_id,
        is_simulation=payload.is_simulation,
        ip_address=client_ip,
        user_agent=user_agent,
        payload_details=payload_details
    )
    db.add(event)
    await db.commit()

    return {
        "status": "recorded",
        "recorded": True,
        "beacon_type": "RubberDucky",
        "token": target_token,
        "equipment_name": eq_name or target_token,
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": payload.is_simulation,
        "message": f"USB 러버더키 비콘 감지 (사용자 탐지: {detection_method})"
    }




