from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from app.core.database import get_db
from app.models.email_dispatch import EmailDispatch
from app.schemas.phishing import (
    SendPhishingEmailRequest,
    SendPhishingEmailResponse,
)
from app.core.mailer import get_available_templates
from app.services.mail_service import execute_email_send


router = APIRouter(prefix="/phishing", tags=["Phishing Emails"])


@router.get("/templates")
async def list_phishing_templates():
    """
    피싱 훈련 전용 이메일 템플릿 목록 조회 API
    """
    return get_available_templates(template_type="phishing")


@router.post("/send", response_model=SendPhishingEmailResponse)
async def dispatch_phishing_email(
    payload: SendPhishingEmailRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    사내 임직원 대상 피싱 훈련 이메일 즉시 발송 API
    """
    return await execute_email_send(payload, db)


@router.get("/dispatches")
async def list_phishing_dispatches(
    is_simulation: Optional[bool] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    피싱 훈련 이메일 전송 내역 목록 조회 API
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
