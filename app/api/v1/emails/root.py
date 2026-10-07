from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from app.core.database import get_db
from app.models.user import User
from app.models.email_dispatch import EmailDispatch
from app.core.config import settings
from app.schemas.email import (
    SendEmailRequest,
    SendEmailResponse,
    EmailTemplateID,
    TemplateTypeFilter
)
from app.core.mailer import (
    render_phishing_email_html,
    get_available_templates
)
from app.services.mail_service import execute_email_send


router = APIRouter(tags=["Emails"])


@router.get("/templates")
async def list_email_templates(type: TemplateTypeFilter = TemplateTypeFilter.ALL):
    """
    공통 이메일 템플릿 목록 조회 API (type="phishing" 또는 type="campaign" 구별 필터 지원)
    """
    tmpl_type = type.value if hasattr(type, "value") else type
    return get_available_templates(template_type=tmpl_type)


@router.get("/template/preview", response_class=HTMLResponse)
async def preview_email_template(
    template_id: EmailTemplateID = EmailTemplateID.SECURITY_NOTICE,
    target_name: str = "홍길동"
):
    """
    선택된 이메일 템플릿(templates/emails/*/*.html) 실시간 HTML 렌더링 미리보기 API
    """
    domain = settings.BASE_URL.rstrip("/")
    tmpl_id = template_id.value if hasattr(template_id, "value") else str(template_id)
    html_content = render_phishing_email_html(
        target_name=target_name or "홍길동",
        domain=domain,
        email_token="preview_sample_token",
        template_id=tmpl_id,
        include_pixel_img=False
    )
    return HTMLResponse(content=html_content, status_code=200)


@router.get("/dispatches")
async def list_all_email_dispatches(
    is_simulation: Optional[bool] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    전체 이메일 전송 내역 목록 조회 API
    """
    stmt = select(EmailDispatch).order_by(EmailDispatch.sent_at.desc())
    if is_simulation is not None:
        stmt = stmt.where(EmailDispatch.is_simulation == is_simulation)
    res = await db.execute(stmt)
    dispatches = res.scalars().all()
    
    return [
        {
            "id": d.id,
            "email_token": d.email_token,
            "user_id": d.user_id,
            "target_email": d.target_email,
            "target_name": d.target_name,
            "template_id": d.template_id,
            "subject": d.subject,
            "is_simulation": d.is_simulation,
            "status": d.status,
            "sent_at": d.sent_at.strftime("%Y-%m-%d %H:%M:%S") if d.sent_at else None
        }
        for d in dispatches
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
