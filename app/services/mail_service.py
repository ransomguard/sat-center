from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Any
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
        이메일 HTML 본문에 트래킹 픽셀 및 개별 클릭 링크 주입
        """
        pixel_url = f"{settings.BASE_URL}{settings.API_V1_STR}/track/pixel/{tracking_token}"
        click_url = f"{settings.BASE_URL}{settings.API_V1_STR}/track/click/{tracking_token}"

        # 템플릿 내 치환 문자열 변환 (USER_NAME 및 기존 TARGET_NAME 호환)
        rendered = raw_html.replace("{{USER_NAME}}", user_name)
        rendered = rendered.replace("{{TARGET_NAME}}", user_name)
        rendered = rendered.replace("{{CLICK_URL}}", click_url)

        # 1x1 Transparent tracking pixel 주입 (body 닫히기 직전)
        pixel_tag = f'<img src="{pixel_url}" width="1" height="1" style="display:none;" alt="" />'
        if "</body>" in rendered:
            rendered = rendered.replace("</body>", f"{pixel_tag}\n</body>")
        else:
            rendered += f"\n{pixel_tag}"

        return rendered


async def execute_email_send(payload: Any, db: AsyncSession):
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
    await stats_broadcaster.broadcast({"type": "email_dispatched"})

    res = await send_phishing_email(
        to_email=to_email,
        target_name=target_name,
        subject=payload.subject,
        template_id=tmpl_id_val,
        email_token=email_token,
        is_simulation=payload.is_simulation
    )

    return {
        "status": "success" if res.get("sent") else "failed",
        "sent": res.get("sent", False),
        "method": res.get("method", "unknown"),
        "to": to_email,
        "email_token": email_token,
        "template_id": payload.template_id,
        "click_url": res.get("click_url"),
        "pixel_url": res.get("pixel_url"),
        "message": res.get("message", "이메일 훈련 발송 작업 완료")
    }
