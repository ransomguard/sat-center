from typing import Optional, Dict, Any
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.event_log import EventLog, EventType
from app.core.events import stats_broadcaster


async def upsert_email_open(
    db: AsyncSession,
    *,
    token: Optional[str],
    occurred_at: Optional[datetime],
    user_id: Optional[int],
    campaign_id: Optional[int],
    is_simulation: bool,
    is_late: bool,
    detection_method: str,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    email_token별 EMAIL_OPEN 이벤트를 1건만 유지합니다. (개봉은 landing/result-view 실제 접속으로만 집계)

    - 기존 EMAIL_OPEN이 없으면 occurred_at(없으면 현재시각=접속 시각)으로 새로 생성합니다.
    - 이미 있으면 그대로 두고(시각 비교/갱신 없음) 중복 생성하지 않습니다.
    반환값: created (신규 생성 여부)
    """
    ts = occurred_at or datetime.now()

    if token:
        existing = (await db.execute(
            select(EventLog.id)
            .where(EventLog.event_type == EventType.EMAIL_OPEN, EventLog.token == token)
            .limit(1)
        )).scalar_one_or_none()
        if existing:
            return False

    payload_details: Dict[str, Any] = {
        "is_simulation": is_simulation,
        "user_id": user_id,
        "detection_method": detection_method,
        "email_token": token,
    }
    if extra:
        payload_details.update(extra)
    if campaign_id:
        payload_details["campaign_id"] = campaign_id
    if is_late:
        payload_details["late_event"] = True

    event = EventLog(
        event_type=EventType.EMAIL_OPEN,
        token=(token or "emt_open")[:64],
        user_id=user_id,
        campaign_id=campaign_id,
        is_simulation=is_simulation,
        ip_address=(ip_address or "Unknown")[:45],
        user_agent=(user_agent or "Unknown")[:500],
        payload_details=payload_details,
        timestamp=ts,
    )
    db.add(event)
    await db.commit()
    # 신규 개봉 생성 시에만 실시간 피드로 push (landing/result-view 공통 1회).
    await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "email_open"})
    return True
