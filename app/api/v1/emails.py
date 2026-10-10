from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from app.core.database import get_db
from app.models.user import User
from app.models.email_dispatch import EmailDispatch
from app.models.campaign import Campaign
from app.core.config import settings
from app.schemas.email import (
    SendEmailRequest,
    SendEmailResponse,
    EmailTemplateID
)
from app.core.mailer import (
    render_email_template,
    get_available_templates,
    PREVIEW_EMAIL_TOKEN
)
from app.services.mail_service import execute_email_send


router = APIRouter(prefix="/emails", tags=["Emails"])


@router.get("/templates")
async def list_email_templates():
    return get_available_templates()


@router.get("/template/preview", response_class=HTMLResponse)
async def preview_email_template(
    template_id: EmailTemplateID = EmailTemplateID.NAVER_NEW_ENV_LOGIN,
    target_name: str = "홍길동",
    target_email: str = "hong.gildong@example.com",
):
    """
    선택된 이메일 템플릿(templates/emails/*/*.html) 실시간 HTML 렌더링 미리보기 API
    """
    base_url = settings.BASE_URL.rstrip("/")
    tmpl_id = template_id.value if hasattr(template_id, "value") else str(template_id)
    html_content = render_email_template(
        target_name=target_name,
        target_email=target_email,
        base_url=base_url,
        email_token=PREVIEW_EMAIL_TOKEN,
        template_id=tmpl_id,
        is_preview=True,
    )
    return HTMLResponse(content=html_content, status_code=200)


@router.get("/dispatches")
async def list_all_email_dispatches(
    is_simulation: Optional[bool] = None,
    campaign_only: bool = False,
    limit: int = 30,
    before_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    전체 이메일 전송 내역 목록 조회 API
    - campaign_only=true: 캠페인으로 발송된 메일(campaign_id 존재)만 조회
    - before_id: 이 id보다 과거(작은 id) 건만 (무한 스크롤 커서), limit: 페이지 크기
    """
    stmt = (
        select(EmailDispatch, Campaign.name)
        .join(Campaign, EmailDispatch.campaign_id == Campaign.id, isouter=True)
        .order_by(EmailDispatch.id.desc())
    )
    if is_simulation is not None:
        stmt = stmt.where(EmailDispatch.is_simulation == is_simulation)
    if campaign_only:
        stmt = stmt.where(EmailDispatch.campaign_id.isnot(None))
    if before_id is not None:
        stmt = stmt.where(EmailDispatch.id < before_id)
    stmt = stmt.limit(limit)
    res = await db.execute(stmt)

    return [
        {
            "id": d.id,
            "email_token": d.email_token,
            "user_id": d.user_id,
            "campaign_id": d.campaign_id,
            "campaign_name": campaign_name,
            "target_email": d.target_email,
            "target_name": d.target_name,
            "template_id": d.template_id,
            "subject": d.subject,
            "is_simulation": d.is_simulation,
            "status": d.status,
            "sent_at": d.sent_at.strftime("%Y-%m-%d %H:%M:%S") if d.sent_at else None
        }
        for d, campaign_name in res.all()
    ]


@router.post("/send", response_model=SendEmailResponse)
async def dispatch_general_email(
    payload: SendEmailRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    공통 이메일 즉시 발송 API
    """
    return await execute_email_send(payload, db)
