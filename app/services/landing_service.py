from typing import Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.email_dispatch import EmailDispatch
from app.models.event_log import EventLog, EventType
from app.core.events import stats_broadcaster
from app.services.score_service import recompute_user_score
from app.services.campaign_service import resolve_campaign_for_token


async def record_landing_click(
    db: AsyncSession,
    token: Optional[str],
    client_ip: Optional[str],
    user_agent: Optional[str],
    template_id: str,
) -> Dict[str, Any]:
    """
    피싱 훈련 랜딩 페이지 진입(링크 클릭)을 기록하고 email_token으로 대상 사용자를 탐지합니다.

    - email_token이 등록된 발송 이력(EmailDispatch)과 일치할 때만 LINK_CLICK 이벤트를 수집하고 점수에 반영합니다.
    - 점수 반영은 recompute 기반이므로 (email_token, link_click)별 최초 1회만 감점됩니다.
    - 등록되지 않은 토큰은 기록·감점에서 제외합니다.
    """
    info: Dict[str, Any] = {
        "token": token or "",
        "template_id": template_id,
        "target_name": "임직원",
        "target_email": None,
        "user_id": None,
        "recorded": False,
    }
    if not token:
        return info

    dispatch = (await db.execute(
        select(EmailDispatch).where(EmailDispatch.email_token == token)
    )).scalar_one_or_none()
    if not dispatch:
        return info

    info["template_id"] = dispatch.template_id or template_id
    info["target_name"] = dispatch.target_name or "임직원"
    info["target_email"] = dispatch.target_email
    info["user_id"] = dispatch.user_id

    campaign_id, is_late = await resolve_campaign_for_token(db, token)
    payload_details = {
        "equipment_name": f"Email Campaign ({info['template_id']})",
        "is_simulation": dispatch.is_simulation,
        "user_id": dispatch.user_id,
        "user_name": info["target_name"],
        "user_email": dispatch.target_email,
        "detection_method": "phishing_landing_click",
        "email_token": token,
        "template_id": info["template_id"],
    }
    if campaign_id:
        payload_details["campaign_id"] = campaign_id
    if is_late:
        payload_details["late_event"] = True

    event = EventLog(
        event_type=EventType.LINK_CLICK,
        token=token,
        user_id=dispatch.user_id,
        campaign_id=campaign_id,
        is_simulation=dispatch.is_simulation,
        ip_address=(client_ip or "0.0.0.0")[:45],
        user_agent=(user_agent or "Unknown")[:500],
        payload_details=payload_details,
    )
    db.add(event)
    await db.commit()

    if not dispatch.is_simulation and not is_late:
        await recompute_user_score(db, dispatch.user_id)
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "link_click"})

    info["recorded"] = True
    return info
