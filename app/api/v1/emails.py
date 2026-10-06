from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Dict, Any

from app.core.database import get_db
from app.models.user import User
from app.schemas.email import (
    SendPhishingEmailRequest,
    SendPhishingEmailResponse,
    EmailTemplateID
)
from app.core.mailer import (
    send_phishing_email,
    render_phishing_email_html,
    get_available_templates
)

router = APIRouter(prefix="/emails", tags=["Phishing Email Campaign"])


from typing import Optional


@router.get("/templates")
async def list_email_templates(type: Optional[str] = None):
    """
    사용 가능한 이메일 템플릿 목록 조회 API (type="email" 또는 type="campaign" 구별 필터 지원)
    """
    return get_available_templates(template_type=type)


import uuid
from app.models.email_dispatch import EmailDispatch


@router.post("/send", response_model=SendPhishingEmailResponse)
async def dispatch_phishing_email(
    payload: SendPhishingEmailRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    사내 임직원 대상 웹 기반 훈련 피싱 이메일 즉시 발송 API (고유 email_token 생성 및 DB 저장)
    """
    to_email = payload.target_email
    target_name = payload.target_name or "임직원"
    user_id = payload.user_id

    # 1. user_id 지정 시 DB 조회하여 이름 및 이메일 자동 추출
    if user_id:
        user_res = await db.execute(select(User).where(User.id == user_id))
        user = user_res.scalar_one_or_none()
        if user:
            to_email = user.email
            target_name = user.name

    if not to_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="수신자 이메일 주소(user_id 또는 target_email)를 지정해야 합니다."
        )

    # 2. 훈련 이메일 전용 고유 트래킹 토큰(email_token) 생성 및 DB 저장
    email_token = f"emt_{uuid.uuid4().hex}"
    tmpl_id_val = payload.template_id.value if hasattr(payload.template_id, "value") else str(payload.template_id)

    dispatch_record = EmailDispatch(
        email_token=email_token,
        user_id=user_id,
        target_email=to_email,
        target_name=target_name,
        template_id=tmpl_id_val,
        subject=payload.subject,
        is_simulation=payload.is_simulation,
        status="simulated" if payload.is_simulation else "sent"
    )
    db.add(dispatch_record)
    await db.commit()

    # 3. 이메일 발송 실행 (Mailtrap SDK 연동 또는 시뮬레이션)
    res = await send_phishing_email(
        to_email=to_email,
        target_name=target_name,
        subject=payload.subject,
        template_id=tmpl_id_val,
        email_token=email_token,
        is_simulation=payload.is_simulation
    )

    return SendPhishingEmailResponse(
        status="success" if res.get("sent") else "failed",
        sent=res.get("sent", False),
        method=res.get("method", "unknown"),
        to=to_email,
        email_token=email_token,
        template_id=payload.template_id,
        click_url=res.get("click_url"),
        pixel_url=res.get("pixel_url"),
        message=res.get("message", "이메일 훈련 발송 작업 완료")
    )


from app.core.config import settings


@router.get("/template/preview", response_class=HTMLResponse)
async def preview_phishing_email_template(
    template_id: EmailTemplateID = EmailTemplateID.PHISHING_SAMPLE,
    target_name: str = "홍길동"
):
    """
    선택된 이메일 템플릿(templates/emails/*.html) 실시간 HTML 렌더링 미리보기 API
    """
    tmpl_val = template_id.value if isinstance(template_id, EmailTemplateID) else str(template_id)
    domain = settings.BASE_URL.rstrip("/")
    html_content = render_phishing_email_html(
        target_name=target_name or "홍길동",
        domain=domain,
        email_token="preview_sample_token",
        template_id=tmpl_val,
        include_pixel_img=True
    )
    return HTMLResponse(content=html_content, status_code=200)


@router.get("/dispatches")
async def list_email_dispatches(
    is_simulation: Optional[bool] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    이메일 훈련 전송 내역 목록 조회 API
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

