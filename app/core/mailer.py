import asyncio
import logging
import random
from pathlib import Path
from typing import Optional, Dict, Any, List
import mailtrap as mt
from jinja2 import Environment, FileSystemLoader
from datetime import datetime

from app.core.config import settings
from app.core.security import mask_email
from app.schemas import EmailTemplateID

logger = logging.getLogger("sat_center.mailer")


DEFAULT_TEMPLATE_ID = EmailTemplateID.NAVER_NEW_ENV_LOGIN.value

# 템플릿 미리보기(/emails/preview)에서 사용하는 이메일 토큰.
# 이 토큰으로 들어온 landing/폼제출 이벤트는 '시뮬레이션 데이터'로 분리 기록된다.
PREVIEW_EMAIL_TOKEN = "preview_sample_token"
AVAILABLE_TEMPLATES: List[Dict[str, str]] = [
    {
        "id": EmailTemplateID.NAVER_NEW_ENV_LOGIN.value,
        "name": "네이버 새로운 환경 로그인",
        "subject": "[네이버] 새로운 환경에서 로그인 되었습니다.",
        "next_url": "https://nid.naver.com.nidlogin.login.%(DOMAIN)s",
        "preview_path": "/landing/naver-login",
    },
    {
        "id": EmailTemplateID.KAKAO_NEW_ENV_LOGIN.value,
        "name": "카카오계정 비밀번호 변경",
        "subject": "[Kakao] 카카오계정 비밀번호가 변경되었습니다.",
        "next_url": "https://accounts.kakao.com.login.%(DOMAIN)s",
        "preview_path": "/landing/kakao-login",
    },
]

# '의심스러운 해외 로그인 위치' 후보. 템플릿 렌더링마다 랜덤으로 1개 주입된다.
# (고정값이 아니며, 같은 캠페인이라도 메일/렌더마다 달라진다.)
SUSPICIOUS_LOGIN_LOCATIONS: List[str] = [
    "해외 (러시아 / 모스크바 추정)",
    "해외 (중국 / 베이징 추정)",
    "해외 (미국 / 로스앤젤레스 추정)",
    "해외 (브라질 / 상파울루 추정)",
    "해외 (네덜란드 / 암스테르담 추정)",
    "해외 (베트남 / 하노이 추정)",
    "해외 (인도 / 뭄바이 추정)",
    "해외 (독일 / 프랑크푸르트 추정)",
    "해외 (나이지리아 / 라고스 추정)",
    "해외 (우크라이나 / 키이우 추정)",
    "해외 (튀르키예 / 이스탄불 추정)",
    "해외 (인도네시아 / 자카르타 추정)",
]

# Jinja2 Environment 초기화 (templates/emails 하위)
EMAIL_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "emails"
email_jinja_env = Environment(loader=FileSystemLoader(EMAIL_TEMPLATES_DIR), autoescape=True)


def is_mailtrap_configured(token: Optional[str] = None) -> bool:
    """
    실제 Mailtrap 발송이 가능한 유효 토큰이 설정되어 있는지 판별합니다.
    토큰이 비어있거나 .env 플레이스홀더(your_..._here 등)면 미설정으로 간주하여 모의(simulation) 처리합니다.
    """
    token = token if token is not None else settings.MAILTRAP_API_TOKEN
    if not token or not token.strip():
        return False
    lowered = token.strip().lower()
    if "your_" in lowered or "_here" in lowered or lowered in {"changeme", "token", "placeholder"}:
        return False
    return True


def get_available_templates() -> List[str]:
    return [x for x in AVAILABLE_TEMPLATES]


def lookalike_base_for_landing(page_slug: str) -> str:
    """
    랜딩 페이지 slug에 대응하는 '사이트별 룩얼라이크 서브도메인' 베이스 URL을 반환한다.
    메일 템플릿이 쓰는 next_url(예: https://nid.naver.com.nidlogin.login.<DOMAIN>)과 동일한 구조.
    (QR 접속 URL도 현재 서버 주소 대신 이 룩얼라이크 호스트를 쓰도록 공용으로 사용한다.)
    매칭되는 템플릿이 없으면 base_url 기준으로 preview URL을 반환한다.
    """
    preview_path = f"/landing/{page_slug}"
    tmpl = next((t for t in AVAILABLE_TEMPLATES if t.get("preview_path") == preview_path), None)
    if not tmpl:
        return f"{settings.BASE_URL}{preview_path}"
    return (tmpl["next_url"] % {"DOMAIN": settings.DOMAIN}).rstrip("/")


def get_template_path(template_id: str = DEFAULT_TEMPLATE_ID) -> Path:
    base_dir = Path(__file__).resolve().parent.parent
    tmpl_id = AVAILABLE_TEMPLATES[0]["id"] + ".html"
    for tmpl in AVAILABLE_TEMPLATES:
        if tmpl["id"] == template_id:
            tmpl_id = tmpl["id"]
            break
    return base_dir / "templates" / "emails" / f"{tmpl_id}.html"


def render_email_template(
    target_name: str,
    target_email: str,
    base_url: str,
    email_token: str,
    template_id: str = DEFAULT_TEMPLATE_ID,
    is_preview: bool = False,
) -> str:
    """
    선택된 이메일 템플릿(templates/emails/*.html)을 Jinja2 context를 활용하여 렌더링 (트래킹 픽셀 <img> 삭제)
    """
    base_url = base_url.rstrip("/")
    domain = base_url.split("//")[1].split("/")[0]
    tmpl_info = next((t for t in AVAILABLE_TEMPLATES if t["id"] == template_id), AVAILABLE_TEMPLATES[0])
    tmpl_filename = f"{tmpl_info['id']}.html"

    masked_email = mask_email(target_email)
    current_time = datetime.now()

    landing_url = tmpl_info["preview_path"]

    context = {
        "TARGET_NAME": target_name,
        "TARGET_EMAIL": target_email,
        "TARGET_MASKED_EMAIL": masked_email,
        "TIME": current_time.strftime("%Y-%m-%d %H:%M:%S"),
        "LOCATION": random.choice(SUSPICIOUS_LOGIN_LOCATIONS),
        "DOMAIN": domain,
        "BASE_URL": base_url,
        "EMAIL_TOKEN": email_token,
    }

    next_url = landing_url if is_preview else (tmpl_info["next_url"] % context)

    template = email_jinja_env.get_template(tmpl_filename)
    return template.render(
        **context,
        NEXT_URL=next_url,
    )


def _send_mailtrap_sdk_sync(
    to_email: str,
    target_name: str,
    subject: str,
    html_body: str,
    custom_variables: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Mailtrap 공식 SDK(mailtrap)를 이용한 이메일 동기 발송 유틸리티 (custom_variables 지원)
    """
    token = settings.MAILTRAP_API_TOKEN
    sender_email = settings.MAILTRAP_SENDER_EMAIL or "hello@demomailtrap.co"
    sender_name = settings.MAILTRAP_SENDER_NAME or "보안인식훈련센터"

    if is_mailtrap_configured(token):
        try:
            mail_kwargs = {
                "sender": mt.Address(email=sender_email, name=sender_name),
                "to": [mt.Address(email=to_email, name=target_name)],
                "subject": subject,
                "html": html_body,
                "category": "Security Awareness Training"
            }
            if custom_variables:
                mail_kwargs["custom_variables"] = custom_variables

            mail = mt.Mail(**mail_kwargs)
            client = mt.MailtrapClient(token=token)
            response = client.send(mail)

            logger.info(f"[Mailtrap SDK] 이메일 발송 성공: {to_email}, CustomVars: {custom_variables}, Response: {response}")
            return {
                "sent": True,
                "method": "mailtrap_sdk",
                "to": to_email,
                "response": str(response),
                "message": f"Mailtrap 공식 SDK를 통해 [{to_email}]로 훈련 이메일이 전송되었습니다."
            }
        except Exception as e:
            logger.error(f"[Mailtrap SDK] 전송 실패: {str(e)}")
            return {
                "sent": False,
                "method": "mailtrap_sdk",
                "error": str(e),
                "message": f"Mailtrap SDK 전송 중 오류 발생: {str(e)}"
            }

    # API 토큰 미설정 시 모의 발송 (Simulation mode)
    logger.info(f"[Mailer Simulation] MAILTRAP_API_TOKEN 미설정 모의 이메일 처리: {to_email}")
    return {
        "sent": True,
        "method": "simulation_mode",
        "to": to_email,
        "message": f"[모의 전송] MAILTRAP_API_TOKEN 미설정으로 모의 전송 처리되었습니다. (수신자: {to_email})"
    }


import uuid


async def send_mail(
    to_email: str,
    target_name: str,
    subject: str,
    template_id: str = DEFAULT_TEMPLATE_ID,
    email_token: Optional[str] = None,
    is_simulation: bool = False,
    user_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    비동기 트래킹 이메일 발송 함수 (고유 email_token 생성 및 Mailtrap SDK custom_variables 지원)
    """
    base_url = settings.BASE_URL.rstrip("/")
    if not email_token:
        email_token = f"emt_{uuid.uuid4().hex}"
    
    html_body = render_email_template(
        target_name=target_name,
        target_email=to_email,
        base_url=base_url,
        email_token=email_token,
        template_id=template_id
    )

    custom_vars = {
        "email_token": email_token,
        "template_id": template_id,
        "target_name": target_name,
        "user_id": str(user_id) if user_id else ""
    }

    if is_simulation:
        return {
            "sent": True,
            "method": "simulation_mode",
            "to": to_email,
            "email_token": email_token,
            "template_id": template_id,
            "domain": base_url,
            "message": f"[시뮬레이션] 모의 이메일 전송이 완결되었습니다. (수신자: {to_email}, email_token: {email_token})"
        }

    # asyncio.to_thread로 Mailtrap SDK 발송 함수 실행
    result = await asyncio.to_thread(_send_mailtrap_sdk_sync, to_email, target_name, subject, html_body, custom_vars)
    result["domain"] = base_url
    result["email_token"] = email_token
    result["template_id"] = template_id
    return result
