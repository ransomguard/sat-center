from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from types import SimpleNamespace
from typing import Optional, Tuple, Dict, Any

from app.core.database import get_db
from app.core.security import verify_beacon_secret, mask_sensitive_data, get_client_ip
from app.models.event_log import EventType
from app.models.user import User
from app.models.device import Device
from app.models.equipment import TrainingEquipment, EquipmentType
from app.models.email_dispatch import EmailDispatch
from app.schemas.tracking import (
    TrackingPayloadBase,
    FormSubmitPayload,
    DuckyBeaconPayload,
    WifiConnectPayload
)
from app.core.config import settings
from app.services.tracking import record_tracks

router = APIRouter(prefix="/track", tags=["Tracking & Beacons"])

# 1x1 투명 GIF 바이너리 (43 bytes)
TRANSPARENT_GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff"
    b"\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00"
    b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


async def get_registered_equipment(token: str, db: AsyncSession) -> Tuple[bool, Optional[Any], Optional[str]]:
    """
    token을 받아 EmailDispatch 또는 TrainingEquipment를 DB에서 검색하여 등록 여부를 검증합니다.
    (email_token 또는 훈련 장비 토큰 모두 지원)
    반환: (is_registered, equipment_obj, equipment_name)
    """
    if not token:
        return False, None, None

    # 1. 훈련 이메일 전용 고유 트래킹 토큰(EmailDispatch) 여부 확인
    dispatch_res = await db.execute(select(EmailDispatch).where(EmailDispatch.email_token == token))
    dispatch = dispatch_res.scalar_one_or_none()
    if dispatch:
        return True, None, f"Email Campaign ({dispatch.template_id})"

    # 2. 최상위 훈련 전용 장비(TrainingEquipment) 여부 확인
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
    훈련 요청 및 Body/QueryParam에서 대상 사용자(임직원)를 탐지/조율합니다.
    1. email_token 기반 DB EmailDispatch 검색 (unique 토큰 매핑 최우선)
    2. 로그인 신원 쿠키(rg_login) 기반
    3. Body 또는 Query의 user_email 기반 검색 (미등록 이메일 시 user_status='unregistered' 기록)
    4. Body의 mac_or_serial 기반 타깃 기기(Device) 검색
    5. Request Header (X-User-Email, X-Target-User-Id) 기반 사용자 검색
    """
    # 1. 고유 트래킹 토큰(email_token 또는 token) 기반 EmailDispatch 검색
    target_token = (
        getattr(payload, "email_token", None) or
        getattr(payload, "token", None) or
        request.query_params.get("email_token") or
        request.query_params.get("token")
    )
    if target_token:
        dispatch_res = await db.execute(select(EmailDispatch).where(EmailDispatch.email_token == target_token))
        dispatch = dispatch_res.scalar_one_or_none()
        if dispatch:
            if dispatch.user_id:
                u_res = await db.execute(select(User).where(User.id == dispatch.user_id))
                u = u_res.scalar_one_or_none()
                if u:
                    return u.id, u.name, u.email, "email_token_dispatch_tracking", {
                        "user_status": "registered",
                        "user_position": u.position,
                        "email_token": target_token,
                        "template_id": dispatch.template_id
                    }
            if dispatch.target_email:
                u_res = await db.execute(select(User).where(User.email == dispatch.target_email))
                u = u_res.scalar_one_or_none()
                if u:
                    return u.id, u.name, u.email, "email_token_dispatch_tracking", {
                        "user_status": "registered",
                        "user_position": u.position,
                        "email_token": target_token,
                        "template_id": dispatch.template_id
                    }
            return None, f"미등록 계정 ({dispatch.target_email})", dispatch.target_email, "email_token_dispatch_tracking", {
                "user_status": "unregistered",
                "raw_email": dispatch.target_email,
                "email_token": target_token,
                "template_id": dispatch.template_id
            }

    # 2. 로그인 신원 쿠키 기반
    login_email = request.cookies.get(settings.LOGIN_COOKIE_NAME)
    if login_email:
        lu = (await db.execute(select(User).where(User.email == login_email))).scalar_one_or_none()
        if lu:
            return lu.id, lu.name, lu.email, "login_cookie", {"user_status": "registered", "user_position": lu.position}

    user_email = (
        getattr(payload, "user_email", None)
        or getattr(payload, "submitted_email_or_id", None)
        or request.query_params.get("user_email")
    )
    mac_or_serial = getattr(payload, "mac_or_serial", None) or request.query_params.get("mac_or_serial")

    # 3. user_email 탐지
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

    # 4. mac_or_serial 기반 타깃 기기(Device) 소유자 매핑
    if mac_or_serial:
        dev_res = await db.execute(
            select(Device).options(selectinload(Device.user)).where(
                (Device.mac_address == mac_or_serial) | (Device.serial_number == mac_or_serial) | (Device.device_token == mac_or_serial)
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
                    "mac_address": dev.mac_address,
                    "serial_number": dev.serial_number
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

    # 5. Request Header 기반 사용자 탐지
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


@router.get("/pixel")
@router.get("/pixel/{path_token}")
async def track_email_pixel(
    request: Request,
    path_token: Optional[str] = None,
    token: Optional[str] = None,
    email_token: Optional[str] = None,
    user_email: Optional[str] = None,
    is_simulation: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    1. 이메일 개봉(Open) 1x1 트래킹 픽셀 수신 API
    - 이메일 본문 내 1x1 투명 GIF 요청이 들어오면 메일을 오픈한 것으로 감지
    - token(email_token) 기반으로 대상 사용자를 탐지하여 EMAIL_OPEN 기록 및 보안 점수(-10) 반영
    """
    client_ip = get_client_ip(request) or "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")
    target_token = (token or email_token or path_token or "").strip() or None

    is_registered, eq_obj, eq_name = await get_registered_equipment(target_token, db)
    user_id, user_name, resolved_email, detection_method, user_extra = await resolve_target_user(
        request,
        SimpleNamespace(
            token=target_token,
            email_token=target_token,
            user_email=user_email,
            is_simulation=is_simulation,
        ),
        db,
    )

    if is_registered or user_id is not None or user_email or is_simulation:
        await record_tracks(
            db,
            request,
            target_token,
            ["email_open"],
            client_ip=client_ip,
            user_agent=user_agent,
            resolved_user=(user_id, user_name, resolved_email, detection_method, user_extra),
            is_simulation=is_simulation,
            equipment_name=eq_name or ("Test Simulation Equipment" if is_simulation else None),
            common_extra={
                "action": "pixel_opened",
            },
        )

    return Response(
        content=TRANSPARENT_GIF_BYTES,
        media_type="image/gif",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )





@router.post("/submit")
async def track_form_submit(
    payload: FormSubmitPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    3. 로그인 폼 입력/제출 트래킹 API (FormSubmitPayload 수신: token, is_simulation, user_email)
    """
    client_ip = get_client_ip(request) or "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")

    token = payload.token
    # 토큰은 선택값입니다. 없거나 미등록(TrainingEquipment 불일치)이어도 수집합니다.
    is_registered, eq_obj, eq_name = await get_registered_equipment(token, db)

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)
    submitted_account = payload.submitted_email_or_id or user_email

    # 통합 로거로 기록: 폼 제출은 (token, form_submit, user_id)별 1회(dedup="user"),
    # QR 유입이면 식별 사용자로 QR_SCAN 소급 귀속(attribute_qr=True). 미리보기 토큰은 강제 시뮬레이션.
    result = await record_tracks(
        db, request, token, ["form_submit"],
        client_ip=client_ip, user_agent=user_agent,
        resolved_user=(user_id, user_name, user_email, detection_method, user_extra),
        is_simulation=payload.is_simulation,
        equipment_name=eq_name or "Test Simulation Equipment",
        common_extra={
            "status": "warning_credentials_submitted",
            "submitted_email_or_id": submitted_account,
            "masked_password": mask_sensitive_data(payload.submitted_password) if payload.submitted_password else None,
        },
        dedup="user",
        attribute_qr=True,
    )
    is_simulation = result["is_simulation"]

    return {
        "status": "recorded",
        "recorded": True,
        "event_type": EventType.FORM_SUBMIT,
        "token": token,
        "equipment_name": eq_name or "Test Simulation Equipment",
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": is_simulation,
        "message": f"로그인 폼 제출 감지 (사용자 탐지: {detection_method})"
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
    client_ip = get_client_ip(request) or "0.0.0.0"
    user_agent = request.headers.get("user-agent", "RubberDuckyPayload")

    target_token = payload.token
    # 실제 비콘(is_simulation=False)은 '등록된 훈련 장비'만 수집한다.
    # (시뮬레이터 playground 핑 is_simulation=True은 예외로 허용)
    is_registered, eq_obj, eq_name = await get_registered_equipment(target_token, db)
    if not is_registered and not payload.is_simulation:
        return {
            "status": "ignored",
            "recorded": False,
            "reason": "unregistered_equipment",
            "token": target_token,
            "message": "등록되지 않은 장비 토큰입니다. 러버더키/USB 비콘은 등록된 훈련 장비만 수집합니다."
        }

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)

    # 비콘은 러버더키뿐 아니라 USB 드롭/기타 훈련 장비일 수 있으므로 실제 장비 유형을 함께 기록하고,
    # 장비 유형에 따라 이벤트 타입을 분리한다. (usb_drop -> USB_DROP, 그 외 -> DUCKY_BEACON)
    equipment_type = eq_obj.equipment_type.value if eq_obj else None
    if eq_obj and eq_obj.equipment_type == EquipmentType.USB_DROP:
        beacon_track, beacon_event_type = "usb_drop", EventType.USB_DROP
    else:
        beacon_track, beacon_event_type = "ducky_beacon", EventType.DUCKY_BEACON

    # 통합 로거로 기록 (비콘은 중복 검사 없이 매번 기록: dedup="none")
    await record_tracks(
        db, request, target_token, [beacon_track],
        client_ip=client_ip, user_agent=user_agent,
        resolved_user=(user_id, user_name, user_email, detection_method, user_extra),
        is_simulation=payload.is_simulation,
        equipment_name=eq_name or target_token,
        common_extra={
            "ducky_id": target_token,
            "equipment_type": equipment_type,
            "status": "usb_payload_executed",
        },
        dedup="none",
    )

    return {
        "status": "recorded",
        "recorded": True,
        "event_type": beacon_event_type.value,
        "beacon_type": equipment_type or "unknown",
        "token": target_token,
        "equipment_name": eq_name or target_token,
        "equipment_type": equipment_type,
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": payload.is_simulation,
        "message": f"USB/장비 비콘 감지 (장비유형: {equipment_type or 'N/A'}, 사용자 탐지: {detection_method})"
    }


@router.post("/wifi")
async def track_wifi_connect(
    payload: WifiConnectPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    5. 악성/훈련용 Wi-Fi(로그 AP, Wi-Fi Pineapple 등) 접속 탐지 수신 API
    (WifiConnectPayload 수신: token, is_simulation, mac_or_serial, user_email, ssid, bssid)

    - token: 등록된 최상위 훈련 장비(Wi-Fi Pineapple 등) 식별값
    - 미등록 훈련 장비의 실제 요청은 수집/카운트에서 제외
    - 접속 단말(mac_or_serial)/이메일/헤더 기반 다중 탐지 체인으로 대상 사용자 식별
    """
    client_ip = get_client_ip(request) or "0.0.0.0"
    user_agent = request.headers.get("user-agent", "WifiProbe")

    target_token = payload.token
    # 토큰은 선택값입니다. 없거나 미등록이어도 수집합니다.
    is_registered, eq_obj, eq_name = await get_registered_equipment(target_token, db)

    user_id, user_name, user_email, detection_method, user_extra = await resolve_target_user(request, payload, db)

    # 통합 로거로 기록 (Wi-Fi 비콘은 중복 검사 없이 매번 기록: dedup="none")
    await record_tracks(
        db, request, target_token, ["wifi_connect"],
        client_ip=client_ip, user_agent=user_agent,
        resolved_user=(user_id, user_name, user_email, detection_method, user_extra),
        is_simulation=payload.is_simulation,
        equipment_name=eq_name or target_token,
        common_extra={
            "status": "rogue_wifi_connected",
            "ssid": payload.ssid,
            "bssid": payload.bssid,
        },
        dedup="none",
    )

    return {
        "status": "recorded",
        "recorded": True,
        "event_type": EventType.WIFI_CONNECT,
        "token": target_token,
        "equipment_name": eq_name or target_token,
        "ssid": payload.ssid,
        "user_name": user_name,
        "user_email": user_email,
        "is_simulation": payload.is_simulation,
        "message": f"악성 Wi-Fi 접속 감지 (사용자 탐지: {detection_method})"
    }




