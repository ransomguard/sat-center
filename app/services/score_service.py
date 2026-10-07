import logging
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.user import User

logger = logging.getLogger("sat_center.scoring")

SCORE_RULES = {
    "open": -10,
    "email_open": -10,
    "click": -25,
    "link_click": -25,
    "form_submit": -50,
    "ducky_beacon": -40,
    "spam_complaint": 20,
}

async def update_user_security_score(
    db: AsyncSession,
    user_id: Optional[int],
    event_type: str
) -> Optional[int]:
    """
    사용자의 보안 인식 점수(security_score)를 이벤트(open, click, form_submit, spam_complaint 등)에 따라 가점/감점 수치화 계산합니다.
    - open: -10점
    - click: -25점
    - form_submit: -50점
    - ducky_beacon: -40점
    - spam_complaint: +20점 (피싱 메일 신고 우수 피드백)
    """
    if not user_id:
        return None

    score_delta = SCORE_RULES.get(event_type.lower(), 0)
    if score_delta == 0:
        return None

    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if not user:
        return None

    old_score = user.security_score or 100
    new_score = max(0, old_score + score_delta)  # 최저 0점 보장
    user.security_score = new_score
    await db.commit()

    logger.info(f"[Score Update] User {user_id} ({user.name}): {event_type} -> {score_delta:+d}pts (Total: {old_score} -> {new_score})")
    return new_score

