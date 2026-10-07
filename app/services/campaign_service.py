from typing import Optional, Tuple
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.models.campaign import Campaign, CampaignStatus
from app.models.user import User, Department
from app.models.email_dispatch import EmailDispatch
from app.models.event_log import EventLog, EventType
from app.core.mailer import get_available_templates, AVAILABLE_TEMPLATES
from app.services.mail_service import execute_email_send
from app.schemas.campaign import CampaignMetrics


DEFAULT_TEMPLATE_ID = "security_notice"


def _resolve_template_code(template_code: Optional[str]) -> str:
    valid_ids = {t["id"] for t in AVAILABLE_TEMPLATES}
    if template_code in valid_ids:
        return template_code
    return DEFAULT_TEMPLATE_ID


def _template_subject(template_code: str) -> str:
    tmpl = next((t for t in AVAILABLE_TEMPLATES if t["id"] == template_code), None)
    return tmpl["default_subject"] if tmpl else "[보안 훈련] 피싱 모의 훈련"


async def _collect_targets(db: AsyncSession, campaign: Campaign) -> list[User]:
    """
    캠페인 대상 지정 방식(target_type)에 따라 대상 임직원 집합을 조회합니다.
    - all: 이메일 보유 전 직원
    - departments: target_refs(부서명 리스트)에 속한 직원
    - users: target_refs(User.id 리스트) 직원
    """
    refs = campaign.target_refs or []
    target_type = campaign.target_type or "all"

    if target_type == "departments" and refs:
        dept_names = [str(r) for r in refs]
        stmt = (
            select(User)
            .join(Department, User.department_id == Department.id, isouter=True)
            .where(User.email.isnot(None), Department.name.in_(dept_names))
        )
    elif target_type == "users" and refs:
        try:
            user_ids = [int(r) for r in refs]
        except (ValueError, TypeError):
            user_ids = []
        stmt = select(User).where(User.email.isnot(None), User.id.in_(user_ids))
    else:  # all
        stmt = select(User).where(User.email.isnot(None))

    return list((await db.execute(stmt)).scalars().all())


async def launch_campaign(db: AsyncSession, campaign: Campaign) -> dict:
    """
    캠페인을 실행하여 대상 부서(또는 전체) 임직원에게 훈련용 피싱 메일을 일괄 발송합니다.
    각 발송 건은 EmailDispatch(campaign_id 연결)로 기록되어 캠페인 타깃 1건이 됩니다.
    """
    template_code = _resolve_template_code(campaign.template_code)
    subject = _template_subject(template_code)
    targets = await _collect_targets(db, campaign)

    sent, failed = 0, 0
    last_error = None
    for user in targets:
        payload = SimpleNamespace(
            user_id=user.id,
            target_email=user.email,
            target_name=user.name,
            template_id=template_code,
            subject=subject,
            is_simulation=False,
        )
        try:
            result = await execute_email_send(payload, db, campaign_id=campaign.id)
            if result.get("sent"):
                sent += 1
            else:
                failed += 1
                last_error = result.get("error") or result.get("message")
        except Exception as e:
            failed += 1
            last_error = str(e)

    campaign.status = CampaignStatus.RUNNING
    if not campaign.started_at:
        campaign.started_at = datetime.now()
    await db.commit()
    await db.refresh(campaign)

    return {"target_count": len(targets), "sent_count": sent, "failed_count": failed, "last_error": last_error}


async def resolve_campaign_for_token(
    db: AsyncSession, email_token: Optional[str]
) -> Tuple[Optional[int], bool]:
    """
    email_token으로 소속 캠페인 ID와 '종료 후 지각 이벤트' 여부를 판별합니다.
    반환: (campaign_id, is_late)
    - 종료(completed)되었거나 ended_at이 지난 캠페인의 이벤트는 is_late=True (통계/점수 제외 대상)
    """
    if not email_token:
        return None, False
    dispatch = (await db.execute(
        select(EmailDispatch).where(EmailDispatch.email_token == email_token)
    )).scalar_one_or_none()
    if not dispatch or not dispatch.campaign_id:
        return None, False

    campaign = (await db.execute(
        select(Campaign).where(Campaign.id == dispatch.campaign_id)
    )).scalar_one_or_none()
    if not campaign:
        return dispatch.campaign_id, False

    is_late = campaign.status == CampaignStatus.COMPLETED or (
        campaign.ended_at is not None and datetime.now() > campaign.ended_at
    )
    return campaign.id, is_late


async def compute_campaign_metrics(db: AsyncSession, campaign_id: int) -> CampaignMetrics:
    """캠페인 단위 타깃/열람/클릭/제출/신고 집계 및 비율 계산 (지각 이벤트 제외)."""
    total_targets = (await db.execute(
        select(func.count(EmailDispatch.id)).where(
            EmailDispatch.campaign_id == campaign_id,
            EmailDispatch.is_simulation == False,  # noqa: E712
        )
    )).scalar_one() or 0

    delivered = (await db.execute(
        select(func.count(EmailDispatch.id)).where(
            EmailDispatch.campaign_id == campaign_id,
            EmailDispatch.is_simulation == False,  # noqa: E712
            EmailDispatch.status.in_(["sent", "delivered"]),
        )
    )).scalar_one() or 0

    async def _distinct_targets(event_type: EventType) -> int:
        return (await db.execute(
            select(func.count(func.distinct(EventLog.token))).where(
                EventLog.campaign_id == campaign_id,
                EventLog.event_type == event_type,
                EventLog.is_simulation == False,  # noqa: E712
                func.coalesce(func.json_extract(EventLog.payload_details, "$.late_event"), 0) == 0,
            )
        )).scalar_one() or 0

    opened = await _distinct_targets(EventType.EMAIL_OPEN)
    clicked = await _distinct_targets(EventType.LINK_CLICK)
    submitted = await _distinct_targets(EventType.FORM_SUBMIT)
    reported = await _distinct_targets(EventType.SPAM_COMPLAINT)

    def _rate(n: int) -> float:
        return round(n / total_targets * 100, 1) if total_targets else 0.0

    return CampaignMetrics(
        total_targets=total_targets,
        delivered=delivered,
        opened=opened,
        clicked=clicked,
        submitted=submitted,
        reported=reported,
        open_rate=_rate(opened),
        click_rate=_rate(clicked),
        submit_rate=_rate(submitted),
    )
