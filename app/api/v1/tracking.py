from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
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
from app.models.email_dispatch import EmailDispatch
from app.schemas.tracking import (
    TrackingPayloadBase,
    EmailPixelPayload,
    LinkClickPayload,
    FormSubmitPayload,
    DuckyBeaconPayload
)
from app.core.events import stats_broadcaster

router = APIRouter(prefix="/track", tags=["Tracking & Beacons"])

# 1x1 투명 GIF 바이너리 43 바이트
TRANSPARENT_GIF_BYTES = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"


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
    1. email_token 기반 DB EmailDispatch 검색 (unique 토큰 매핑)
    2. Body 또는 Query의 user_email 기반 검색 (미등록 이메일 시 user_status='unregistered' 기록)
    3. Body의 mac_or_serial 기반 타깃 기기(Device) 검색
    4. Request Header (X-User-Email, X-Target-User-Id) 기반 사용자 검색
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
            return None, f"미등록 계정 ({dispatch.target_email})", dispatch.target_email, "email_token_dispatch_tracking", {
                "user_status": "unregistered",
                "raw_email": dispatch.target_email,
                "email_token": target_token,
                "template_id": dispatch.template_id
            }

    user_email = getattr(payload, "user_email", None) or request.query_params.get("user_email")
    mac_or_serial = getattr(payload, "mac_or_serial", None) or request.query_params.get("mac_or_serial")

    # 2. user_email 탐지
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

    # 3. mac_or_serial 기반 타깃 기기(Device) 소유자 매핑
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

    # 4. Request Header 기반 사용자 탐지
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
async def track_email_open_get(
    request: Request,
    email_token: Optional[str] = None,
    token: Optional[str] = None,
    user_email: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    이메일 개봉 1x1 트래킹 픽셀 HTTP GET 요청 수신 API (email_token 기반 사용자 자동 탐지 및 1x1 투명 GIF 이미지 반환)
    """
    token_val = email_token or token or ""
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "EmailClientPixel")

    # 미리보기 토큰(preview_sample_token 등)이나 빈 토큰인 경우 개봉 이벤트 로깅 제외
    if not token_val or token_val == "preview_sample_token" or token_val.startswith("preview_"):
        return Response(content=TRANSPARENT_GIF_BYTES, media_type="image/gif")

    dispatch_res = await db.execute(select(EmailDispatch).where(EmailDispatch.email_token == token_val))
    dispatch = dispatch_res.scalar_one_or_none()
    is_sim = dispatch.is_simulation if dispatch else False

    dummy_payload = TrackingPayloadBase(token=token_val, is_simulation=is_sim)
    if user_email:
        setattr(dummy_payload, "user_email", user_email)

    user_id, user_name, target_email, detection_method, user_extra = await resolve_target_user(request, dummy_payload, db)

    payload_details = {
        "equipment_name": f"Email Campaign ({dispatch.template_id})" if dispatch else "Phishing Email Open Pixel",
        "is_simulation": is_sim,
        "user_id": user_id,
        "user_name": user_name,
        "user_email": target_email,
        "detection_method": detection_method,
        "email_token": token_val,
        **user_extra
    }

    event = EventLog(
        event_type=EventType.EMAIL_OPEN,
        token=token_val,
        user_id=user_id,
        is_simulation=is_sim,
        ip_address=client_ip,
        user_agent=user_agent,
        payload_details=payload_details
    )
    db.add(event)
    await db.commit()
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "email_open"})

    return Response(content=TRANSPARENT_GIF_BYTES, media_type="image/gif")


@router.get("/click", response_class=HTMLResponse)
async def track_link_click_get(
    request: Request,
    email_token: Optional[str] = None,
    token: Optional[str] = None,
    user_email: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    피싱 링크 클릭 HTTP GET 브라우저 요청 수신 API (email_token 기반 사용자 탐지 및 보안 훈련 경고 페이지 반환)
    """
    token_val = email_token or token or ""
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "UnknownBrowser")

    dispatch_res = await db.execute(select(EmailDispatch).where(EmailDispatch.email_token == token_val))
    dispatch = dispatch_res.scalar_one_or_none()
    is_sim = dispatch.is_simulation if dispatch else False

    dummy_payload = TrackingPayloadBase(token=token_val, is_simulation=is_sim)
    if user_email:
        setattr(dummy_payload, "user_email", user_email)

    user_id, user_name, target_email, detection_method, user_extra = await resolve_target_user(request, dummy_payload, db)

    payload_details = {
        "equipment_name": f"Email Campaign ({dispatch.template_id})" if dispatch else "Phishing Email Link Click",
        "is_simulation": is_sim,
        "user_id": user_id,
        "user_name": user_name,
        "user_email": target_email,
        "detection_method": detection_method,
        "email_token": token_val,
        **user_extra
    }

    # 미리보기 토큰인 경우 EventLog 기록 및 카운트 제외
    if token_val and token_val != "preview_sample_token" and not token_val.startswith("preview_"):
        event = EventLog(
            event_type=EventType.LINK_CLICK,
            token=token_val,
            user_id=user_id,
            is_simulation=is_sim,
            ip_address=client_ip,
            user_agent=user_agent,
            payload_details=payload_details
        )
        db.add(event)
        await db.commit()
        await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "link_click"})

    html_content = f"""<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <title>RansomGuard SAT Center - 보안 훈련 안내</title>
    <style>
        body {{ font-family: 'Apple SD Gothic Neo', sans-serif; background: #0f172a; color: #f8fafc; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; }}
        .card {{ background: rgba(30, 41, 59, 0.85); border: 1px solid #334155; border-radius: 12px; padding: 2.5rem; max-width: 520px; text-align: center; box-shadow: 0 10px 30px rgba(0,0,0,0.5); backdrop-filter: blur(10px); }}
        .badge {{ background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444; padding: 6px 14px; border-radius: 20px; font-size: 0.85rem; font-weight: bold; display: inline-block; margin-bottom: 1.25rem; }}
        h2 {{ margin-top: 0; color: #fff; font-size: 1.4rem; }}
        p {{ color: #94a3b8; font-size: 0.95rem; line-height: 1.6; }}
        .info-box {{ background: rgba(15, 23, 42, 0.6); border: 1px solid #334155; border-radius: 8px; padding: 1rem; margin-top: 1.5rem; font-size: 0.82rem; color: #cbd5e1; text-align: left; }}
    </style>
</head>
<body>
    <div class="card">
        <div class="badge">⚠️ 피싱 훈련 링크 감지</div>
        <h2>사내 보안 인식 훈련 안내</h2>
        <p>방금 클릭하신 메일 링크는 <strong>RansomGuard 사내 보안 인식 훈련용 모의 피싱 메시지</strong>입니다.</p>
        <p>실제 해킹 공격이나 악성코드가 아니니 안심하시기 바라며, 출처가 불분명한 메일의 첨부파일이나 링크 접속 시 항시 주의해 주시기 바랍니다.</p>
        <div class="info-box">
            <div>• 훈련 대상자: <strong>{user_name}</strong> ({target_email or '미등록 계정'})</div>
            <div>• 수신 메일 토큰: <code>{token_val}</code></div>
            <div>• 탐지 시각: 방금 전</div>
        </div>
    </div>
</body>
</html>"""
    return HTMLResponse(content=html_content, status_code=200)


@router.post("/pixel")
async def track_email_open(
    payload: EmailPixelPayload,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    1. 피싱 이메일 개봉 트래킹 API (POST JSON 수신)
    """
    client_ip = request.client.host if request.client else "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")

    token = payload.token

    if not token or token == "preview_sample_token" or token.startswith("preview_"):
        return {
            "status": "ignored",
            "recorded": False,
            "reason": "preview_token",
            "message": "미리보기 템플릿 토큰이므로 트래킹 수집에서 제외되었습니다.",
            "token": token
        }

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
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "email_open"})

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
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "link_click"})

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
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "form_submit"})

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
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "ducky_beacon"})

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




