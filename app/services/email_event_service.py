from typing import Optional, Dict, Any, Tuple
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.event_log import EventLog, EventType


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
    overwrite_if_earlier: bool = False,
) -> Tuple[bool, bool]:
    """
    email_token별 EMAIL_OPEN 이벤트를 1건만 유지하며 '최초(가장 이른) 개봉 시각'을 보존합니다.

    - 기존 EMAIL_OPEN이 없으면 occurred_at(없으면 현재시각)으로 새로 생성합니다.
    - 기존이 있으면:
        - overwrite_if_earlier=True 이고 occurred_at이 저장값보다 이르면 timestamp를 갱신합니다.
        - 그 외에는 무시합니다.
    반환값: (created, updated)
    """
    ts = occurred_at or datetime.now()

    existing = None
    if token:
        existing = (await db.execute(
            select(EventLog)
            .where(EventLog.event_type == EventType.EMAIL_OPEN, EventLog.token == token)
            .order_by(EventLog.timestamp.asc())
            .limit(1)
        )).scalar_one_or_none()

    if existing:
        updated = False
        if overwrite_if_earlier and occurred_at is not None and occurred_at < existing.timestamp:
            existing.timestamp = occurred_at
            details = dict(existing.payload_details or {})
            details["open_time_updated_by"] = detection_method
            existing.payload_details = details
            updated = True
            await db.commit()
        return False, updated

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
    return True, False
