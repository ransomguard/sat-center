import logging
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.models.user import User
from app.models.event_log import EventLog, EventType

logger = logging.getLogger("sat_center.scoring")

# 모든 사용자의 기본(중립) 보안 인식 점수. 이벤트가 없으면 0.
BASE_SCORE = 0

# 이벤트 유형(EventType.value)별 가점/감점 규칙
SCORE_RULES = {
    "email_open": -10,       # 이메일 오픈
    "link_click": -25,       # 메일 내 링크 클릭
    "qr_scan": -25,          # QR 코드 스캔 (링크 클릭과 동급의 위험 유입)
    "form_submit": -50,      # 로그인 폼 제출 (계정 유출 위험)
    "ducky_beacon": -40,     # USB 러버더키 비콘 실행
    "usb_drop": -40,         # USB 드롭 파일 열람 (출처 불명 USB 연결·실행)
    "wifi_connect": -30,     # 악성 Wi-Fi 접속
    "spam_complaint": 20,    # 스팸 메일 신고 (우수 대응)
    "unsubscribe": 0,        # 수신 거부 (기록만, 점수 영향 없음)
}


def score_delta_for(event_type) -> int:
    """이벤트 유형(EventType 또는 문자열)의 점수 변동치 조회"""
    key = event_type.value if isinstance(event_type, EventType) else str(event_type)
    return SCORE_RULES.get(key.lower(), 0)


async def recompute_user_score(db: AsyncSession, user_id: Optional[int]) -> Optional[int]:
    """
    사용자의 실제(비시뮬레이션) 훈련 이벤트를 전수 집계하여 보안 인식 점수를 재계산합니다.

    - 기준 점수(BASE_SCORE=0, 중립)에서 시작하여 (email_token, event_type)별로 **최초 1회만** 가·감점 반영.
      즉 동일 토큰으로 같은 유형 이벤트가 여러 번 수집되어도 점수에는 한 번만 적용됩니다.
    - 시뮬레이터 모의 핑(is_simulation=True)은 집계에서 제외합니다.
    - 상·하한을 두지 않습니다. 스팸 신고 등 우수 대응이 누적되면 양수로 올라가고,
      위험 행위가 누적되면 음수로 내려갑니다. (0 = 이벤트 없는 중립, 부호가 곧 위험/우수 성향)
    """
    if not user_id:
        return None

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        return None

    # (token, event_type) 쌍을 distinct 집계하여 유형별 1회만 반영
    # 종료된 캠페인의 지각 이벤트(payload_details.late_event)는 점수 집계에서 제외
    rows = (await db.execute(
        select(EventLog.token, EventLog.event_type)
        .where(
            EventLog.user_id == user_id,
            EventLog.is_simulation == False,  # noqa: E712
            func.coalesce(func.json_extract(EventLog.payload_details, "$.late_event"), 0) == 0,
        )
        .distinct()
    )).all()

    score = BASE_SCORE
    for _token, event_type in rows:
        score += score_delta_for(event_type)

    old_score = user.security_score
    user.security_score = score
    await db.commit()

    logger.info(f"[Score Recompute] User {user_id} ({user.name}): {old_score} -> {score} (events={len(rows)})")
    return score


async def recompute_all_scores(db: AsyncSession) -> None:
    """등록된 모든 사용자의 보안 인식 점수를 수집된 이벤트 기준으로 재계산합니다. (시드/일괄 반영용)"""
    user_ids = (await db.execute(select(User.id))).scalars().all()
    for uid in user_ids:
        await recompute_user_score(db, uid)
