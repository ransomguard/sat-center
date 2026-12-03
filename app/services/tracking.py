from typing import Optional, Dict, Any, List, Tuple
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.models.email_dispatch import EmailDispatch
from app.models.event_log import EventLog, EventType
from app.models.user import User
from app.core.events import stats_broadcaster
from app.core.mailer import PREVIEW_EMAIL_TOKEN
from app.services.score_service import recompute_user_score
from app.services.campaign_service import resolve_campaign_for_token
from app.services.qr_service import (
    resolve_qr_for_token,
    qr_payload_tag,
    attribute_qr_scan_to_user,
)


# tracks(액션 문자열) -> EventType. track 문자열은 EventType 값과 동일하게 사용한다.
# (예: "email_open" -> EMAIL_OPEN, "link_click" -> LINK_CLICK)
_TRACK_TO_EVENT = {e.value: e for e in EventType}
_TRACK_TO_EVENT["nfc"] = EventType.NFC_TAG
# 타임스탬프 정렬용 표준 순서 (개봉 < 스캔/장치 < 클릭 < 폼제출)
_TRACK_ORDER = [
    EventType.EMAIL_OPEN.value,
    EventType.QR_SCAN.value,
    EventType.NFC_TAG.value,
    EventType.DUCKY_BEACON.value,
    EventType.USB_DROP.value,
    EventType.WIFI_CONNECT.value,
    EventType.LINK_CLICK.value,
    EventType.FORM_SUBMIT.value,
]

# 사용자 탐지 결과 튜플: (user_id, user_name, user_email, detection_method, user_extra)
ResolvedUser = Tuple[Optional[int], Optional[str], Optional[str], str, Dict[str, Any]]


def _logged_in_email(request) -> Optional[str]:
    try:
        return request.cookies.get(settings.LOGIN_COOKIE_NAME) if request else None
    except Exception:
        return None


async def record_tracks(
    db: AsyncSession,
    request,
    token: Optional[str],
    tracks: List[str],
    *,
    template_id: str = "",
    client_ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    # --- 엔드포인트별 확장 옵션 ---
    resolved_user: Optional[ResolvedUser] = None,
    is_simulation: Optional[bool] = None,
    equipment_name: Optional[str] = None,
    common_extra: Optional[Dict[str, Any]] = None,
    dedup: str = "user_ip",
    event_id: Optional[str] = None,
    base_time: Optional[datetime] = None,
    attribute_qr: bool = False,
) -> Dict[str, Any]:
    """
    모든 이벤트 로깅을 담당하는 단일 통합 함수.

    landing/result-view는 물론 `/track/pixel`·`/track/submit`·`/track/beacon`·`/track/wifi`까지
    모든 엔드포인트의 EventLog 기록이 이 함수를 거친다.
    사용처는 "토큰 + 처리할 tracks(+엔드포인트별 옵션)"만 넘기면 된다.

    - 대상 사용자 탐지:
        * ``resolved_user``가 주어지면 그대로 사용(트래킹 엔드포인트의 다중 탐지 체인 결과).
        * 없으면 내부 탐지: ① email_token(EmailDispatch) → ② 로그인 신원 쿠키(rg_login) → ③ 미식별.
    - 시뮬레이션 여부: ``is_simulation`` 지정 시 그 값(미리보기 토큰이면 항상 True),
      미지정 시 미리보기/발송(EmailDispatch) 정보로 자동 판정.
    - 캠페인 연동·지각 이벤트 판별·QR 유입 태그를 자동 반영.
    - 멱등 기록(``dedup``):
        * ``user_ip``  — (token, type, user_id) / 익명은 (token, type, IP) 기준 1회 (픽셀·landing·result-view)
        * ``user``     — (token, type, user_id) 기준 1회, 토큰 없으면 매번 기록 (폼 제출)
        * ``none``     — 중복 검사 없이 항상 기록 (러버더키/USB/Wi-Fi 비콘)
    - 실제(비시뮬·비지각) 이벤트가 사용자에게 기록되면 점수를 재계산한다.
    - ``attribute_qr=True``면 식별된 사용자로 같은 IP의 미귀속 QR_SCAN을 소급 귀속한다(폼 제출).

    반환값: 처리 요약 dict (landing 템플릿 렌더 및 엔드포인트 응답 구성용).
    """
    info: Dict[str, Any] = {
        "token": token or "", "user_id": None,
        "target_name": "임직원", "target_email": None,
        "recorded": False, "is_simulation": False, "is_late": False, "new_score": None,
    }
    if not tracks:
        return info

    # --- 대상 사용자 탐지 ---
    user_id = user_name = user_email = None
    method = "tracks"
    user_extra: Dict[str, Any] = {}
    dispatch: Optional[EmailDispatch] = None

    if token:
        dispatch = (await db.execute(
            select(EmailDispatch).where(EmailDispatch.email_token == token)
        )).scalar_one_or_none()

    if resolved_user is not None:
        user_id, user_name, user_email, method, user_extra = resolved_user
        user_extra = dict(user_extra or {})
    else:
        if dispatch:
            user_id, user_name, user_email = dispatch.user_id, dispatch.target_name, dispatch.target_email
            if user_id is None and user_email:
                u = (await db.execute(select(User).where(User.email == user_email))).scalar_one_or_none()
                if u:
                    user_id, user_name = u.id, u.name
            method = "email_landing"
        if user_id is None:
            login_email = _logged_in_email(request)
            if login_email:
                u = (await db.execute(select(User).where(User.email == login_email))).scalar_one_or_none()
                if u:
                    user_id, user_name, user_email, method = u.id, u.name, u.email, "login_cookie"
        if user_id is None and not user_email and request and hasattr(request, "query_params"):
            q_email = request.query_params.get("user_email")
            if q_email:
                u = (await db.execute(select(User).where(User.email == q_email))).scalar_one_or_none()
                if u:
                    user_id, user_name, user_email, method = u.id, u.name, u.email, "query_user_email"
                else:
                    user_name, user_email, method = f"미등록 계정 ({q_email})", q_email, "unregistered_query_email"

    qr = await resolve_qr_for_token(db, token)
    is_preview = token == PREVIEW_EMAIL_TOKEN
    if method == "tracks":
        method = "qr_landing_scan" if qr else ("email_preview" if is_preview else "tracks")

    req_sim = False
    if request and hasattr(request, "query_params"):
        req_sim = str(request.query_params.get("is_simulation") or "").strip().lower() in ("true", "1", "yes")

    if is_simulation is not None:
        is_sim = bool(is_simulation) or is_preview
    else:
        is_sim = is_preview or req_sim or (dispatch.is_simulation if dispatch else False)

    campaign_id, is_late = await resolve_campaign_for_token(db, token)
    tmpl = (dispatch.template_id if dispatch else None) or template_id

    info.update({
        "user_id": user_id,
        "target_name": user_name or "임직원",
        "target_email": user_email,
        "is_simulation": is_sim,
        "is_late": is_late,
    })

    # --- tracks 기록 (표준 순서, 멱등) ---
    base = base_time or datetime.now()
    ip = (client_ip or "0.0.0.0")[:45]
    written_any = False
    recorded_real = False
    for i, track in enumerate(_TRACK_ORDER):
        if track not in tracks:
            continue
        evt = _TRACK_TO_EVENT[track]

        if await _is_duplicate(db, evt, token, user_id, ip, dedup, event_id):
            continue

        payload: Dict[str, Any] = {
            "is_simulation": is_sim,
            "user_id": user_id,
            "user_name": user_name,
            "user_email": user_email,
            "detection_method": method,
        }
        if tmpl:
            payload["template_id"] = tmpl
        eqn = equipment_name or (f"Email Campaign ({tmpl})" if dispatch else None)
        if eqn:
            payload["equipment_name"] = eqn
        if dispatch:
            payload["email_token"] = token
            payload["via_email"] = True
        if qr:
            payload.update(qr_payload_tag(qr))
        if campaign_id:
            payload["campaign_id"] = campaign_id
        if is_late:
            payload["late_event"] = True
        if user_extra:
            payload.update(user_extra)
        if common_extra:
            payload.update(common_extra)

        db.add(EventLog(
            event_type=evt,
            token=(token or f"emt_{track}")[:64],
            user_id=user_id,
            campaign_id=campaign_id,
            is_simulation=is_sim,
            ip_address=ip,
            user_agent=(user_agent or "Unknown")[:500],
            payload_details=payload,
            timestamp=base + timedelta(milliseconds=i),
        ))
        await db.commit()
        await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": evt.value})
        written_any = True
        info["recorded"] = True
        recorded_real = recorded_real or (not is_sim and not is_late and user_id is not None)

    # QR 유입 폼 제출 등: 식별된 사용자로 미귀속 QR_SCAN 소급 귀속 (점수 재계산 전에 수행)
    did_attribute = False
    if attribute_qr and qr and user_id and not is_sim:
        did_attribute = await attribute_qr_scan_to_user(db, token, user_id, ip, user_name, user_email)

    if user_id is not None and not is_sim and (recorded_real or did_attribute):
        info["new_score"] = await recompute_user_score(db, user_id)

    return info


async def _is_duplicate(
    db: AsyncSession,
    evt: EventType,
    token: Optional[str],
    user_id: Optional[int],
    ip: str,
    dedup: str,
    event_id: Optional[str],
) -> bool:
    """dedup 전략별 중복 이벤트 존재 여부 검사."""
    if dedup == "none" or evt == EventType.NFC_TAG:
        return False

    if dedup == "event_id":
        if not event_id:
            return False  # 식별자가 없으면 재전송 판별 불가 -> 기록
        q = select(EventLog.id).where(
            EventLog.event_type == evt,
            EventLog.payload_details["event_id"].as_string() == event_id,
        ).limit(1)
        return (await db.execute(q)).scalar_one_or_none() is not None

    if dedup == "user":
        # 폼 제출: (token, type, user_id)별 1회. 토큰이 없으면 식별 불가하므로 매번 기록.
        if not token:
            return False
        q = select(EventLog.id).where(EventLog.token == token, EventLog.event_type == evt)
        q = q.where(EventLog.user_id == user_id) if user_id is not None else q.where(EventLog.user_id.is_(None))
        return (await db.execute(q.limit(1))).scalar_one_or_none() is not None

    # 기본: "user_ip" (landing/result-view)
    if not token:
        return False
    q = select(EventLog.id).where(EventLog.token == token, EventLog.event_type == evt)
    if user_id is not None:
        q = q.where(EventLog.user_id == user_id)
    else:
        # 익명 유입은 IP별 1회 (예: 같은 QR 포스터를 서로 다른 단말이 스캔)
        q = q.where(EventLog.user_id.is_(None), EventLog.ip_address == ip)
    return (await db.execute(q.limit(1))).scalar_one_or_none() is not None
