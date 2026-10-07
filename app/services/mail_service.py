from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Any, Optional
import uuid

from app.models.user import User
from app.models.email_dispatch import EmailDispatch
from app.core.mailer import send_phishing_email
from app.core.config import settings
from app.core.events import stats_broadcaster


class MailService:
    """피싱 훈련 이메일 템플릿 바인딩 및 발송 서비스"""

    @staticmethod
    def render_phishing_email(
        raw_html: str,
        user_name: str,
        tracking_token: str
    ) -> str:
        """
        이메일 HTML 본문 사용자 변수 치환
        """
        rendered = raw_html.replace("{{USER_NAME}}", user_name)
        rendered = rendered.replace("{{TARGET_NAME}}", user_name)
        return rendered


async def execute_email_send(payload: Any, db: AsyncSession, campaign_id: Optional[int] = None):
    to_email = payload.target_email
    target_name = payload.target_name or "임직원"
    user_id = payload.user_id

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

    email_token = f"emt_{uuid.uuid4().hex}"
    tmpl_id_val = payload.template_id.value if hasattr(payload.template_id, "value") else str(payload.template_id)

    # 발송 시점에 생성된 email_token을 DB에 저장 (웹훅은 이 레코드의 상태만 갱신)
    dispatch_record = EmailDispatch(
        email_token=email_token,
        user_id=user_id,
        target_email=to_email,
        target_name=target_name,
        template_id=tmpl_id_val,
        subject=payload.subject,
        is_simulation=payload.is_simulation,
        campaign_id=campaign_id,
        status="simulated" if payload.is_simulation else "sent"
    )
    db.add(dispatch_record)
    await db.commit()

    res = await send_phishing_email(
        to_email=to_email,
        target_name=target_name,
        subject=payload.subject,
        template_id=tmpl_id_val,
        email_token=email_token,
        is_simulation=payload.is_simulation,
        user_id=user_id
    )

    if not res.get("sent"):
        dispatch_record.status = "failed"
        await db.commit()

    await stats_broadcaster.broadcast({"type": "email_dispatched", "status": dispatch_record.status})

    return {
        "status": "success" if res.get("sent") else "failed",
        "sent": res.get("sent", False),
        "method": res.get("method", "unknown"),
        "to": to_email,
        "email_token": email_token,
        "template_id": payload.template_id,
        "message": res.get("message", "이메일 훈련 발송 작업 완료")
    }
