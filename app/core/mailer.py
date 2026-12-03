import asyncio
import logging
import random
import re
import smtplib
import ssl
import uuid
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Optional, Dict, Any, List

from jinja2 import Environment, FileSystemLoader

from app.core.config import settings
from app.core.landing import landing_compose_base_url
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


def _is_valid_setting(val: Optional[str]) -> bool:
    if not val or not str(val).strip():
        return False
    lowered = str(val).strip().lower()
    if "your_" in lowered or "_here" in lowered or lowered in {"changeme", "placeholder"}:
        return False
    return True


def is_smtp_configured() -> bool:
    """
    실제 SMTP 메일 서버 발송이 가능한 설정(SMTP_HOST, SMTP_USER, SMTP_PASS)이 되어 있는지 판별합니다.
    필수 값이 비어있거나 플레이스홀더면 미설정으로 간주하여 모의(simulation) 처리합니다.
    """
    return (
        _is_valid_setting(settings.SMTP_HOST)
        and _is_valid_setting(settings.SMTP_USER)
        and _is_valid_setting(settings.SMTP_PASS)
    )


def get_available_templates() -> List[str]:
    return [x for x in AVAILABLE_TEMPLATES]


def lookalike_base_for_landing(page_slug: str) -> str:
    """
    랜딩 페이지 slug에 대응하는 '사이트별 룩얼라이크 서브도메인' 베이스 URL을 반환한다.
    1. Docker Compose 파일(docker-compose.yml 및 include 파일)의 랜딩 컨테이너에 연결된 도메인 자동 탐지
    2. 메일 템플릿이 쓰는 next_url(예: https://nid.naver.com.nidlogin.login.<DOMAIN>) 폴백
    3. 매칭되는 도메인이 없으면 base_url 기준으로 preview URL(/landing/<slug>)을 반환한다.
    """
    compose_base = landing_compose_base_url(page_slug)
    if compose_base:
        return compose_base

    preview_path = f"/landing/{page_slug}"
    tmpl = next((t for t in AVAILABLE_TEMPLATES if t.get("preview_path") == preview_path), None)
    if not tmpl:
        return f"{settings.BASE_URL.rstrip('/')}{preview_path}"
    return (tmpl["next_url"] % {"DOMAIN": settings.DOMAIN}).rstrip("/")


def get_template_path(template_id: str = DEFAULT_TEMPLATE_ID) -> Path:
    base_dir = Path(__file__).resolve().parent.parent
    tmpl_id = AVAILABLE_TEMPLATES[0]["id"] + ".html"
    for tmpl in AVAILABLE_TEMPLATES:
        if tmpl["id"] == template_id:
            tmpl_id = tmpl["id"]
            break
    return base_dir / "templates" / "emails" / f"{tmpl_id}.html"


def inject_tracking_pixel(html_body: str, base_url: str, email_token: str) -> str:
    """
    발송용 HTML 본문에 1x1 투명 트래킹 픽셀 <img> 태그를 자동 삽입합니다.
    템플릿 파일 자체에 픽셀 태그를 넣지 않고, 발송/렌더링 시점에 </body>(또는 </html>) 직전에
    자동 치환(replace) 방식으로 삽입합니다.
    """
    if not email_token:
        return html_body
    pixel_url = f"{base_url.rstrip('/')}{settings.API_V1_STR}/track/pixel?token={email_token}"
    if pixel_url in html_body:
        return html_body
    pixel_tag = (
        f'<img src="{pixel_url}" width="1" height="1" alt="" border="0" '
        f'style="width:1px;height:1px;border:0;outline:none;text-decoration:none;" />'
    )
    if re.search(r"</body\s*>", html_body, flags=re.IGNORECASE):
        return re.sub(
            r"(</body\s*>)",
            f"{pixel_tag}\\1",
            html_body,
            count=1,
            flags=re.IGNORECASE,
        )
    if re.search(r"</html\s*>", html_body, flags=re.IGNORECASE):
        return re.sub(
            r"(</html\s*>)",
            f"{pixel_tag}\\1",
            html_body,
            count=1,
            flags=re.IGNORECASE,
        )
    return html_body + pixel_tag


# 로그인 폼 제출 시 표시할 기본 에러 문구 (미설정 시 기본값)
DEFAULT_SUBMIT_ERROR_MSG = "에러: 잠시 오류가 발생했습니다. 다시 시도해 주세요."


def render_email_template(
    target_name: str,
    target_email: str,
    base_url: str,
    email_token: str,
    template_id: str = DEFAULT_TEMPLATE_ID,
    is_preview: bool = False,
    redirect_url: Optional[str] = None,
    error_msg: Optional[str] = None,
) -> str:
    """
    선택된 이메일 템플릿(templates/emails/*.html)을 Jinja2 context를 활용하여 렌더링.
    실제 발송(is_preview=False) 시에는 렌더링된 HTML의 </body> 직전에 1x1 트래킹 픽셀 태그를 자동 치환 삽입하며,
    미리보기(is_preview=True) 시에는 픽셀을 삽입하지 않아 미리보기 열람이 개봉으로 집계되지 않도록 한다.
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
    err_text = (error_msg or "").strip() or DEFAULT_SUBMIT_ERROR_MSG
    from urllib.parse import quote
    safe_err = quote(err_text, safe="")
    context["ERROR_MSG"] = err_text
    context["ERROR_PARAM"] = f"&error_msg={safe_err}"

    if redirect_url and redirect_url.strip():
        safe_r = quote(redirect_url.strip(), safe=":/%?=&")
        context["REDIRECT_URL"] = safe_r
        context["REDIRECT_PARAM"] = f"&redirect_url={safe_r}&error_msg={safe_err}"
    else:
        context["REDIRECT_URL"] = ""
        context["REDIRECT_PARAM"] = ""

    template = email_jinja_env.get_template(tmpl_filename)
    rendered = template.render(
        **context,
        NEXT_URL=next_url,
    )
    if not is_preview:
        rendered = inject_tracking_pixel(rendered, base_url, email_token)
    return rendered


def _send_smtp_sync(
    to_email: str,
    target_name: str,
    subject: str,
    html_body: str,
) -> Dict[str, Any]:
    """
    표준 SMTP(SSL/TLS) 서버를 이용한 이메일 동기 발송 유틸리티
    - SMTP_HOST, SMTP_PORT, SMTP_SECURE(True=SSL/465, False=STARTTLS/587), SMTP_USER, SMTP_PASS 사용
    """
    if is_smtp_configured():
        host = (settings.SMTP_HOST or "").strip()
        port = int(settings.SMTP_PORT or 465)
        secure = bool(settings.SMTP_SECURE)
        user = (settings.SMTP_USER or "").strip()
        password = settings.SMTP_PASS or ""
        sender_email = (settings.SMTP_SENDER_EMAIL or user).strip()
        sender_name = settings.SMTP_SENDER_NAME or "보안인식훈련센터"

        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = formataddr((sender_name, sender_email))
            msg["To"] = formataddr((target_name, to_email))
            msg.set_content("HTML을 지원하는 메일 클라이언트에서 확인해 주세요.")
            msg.add_alternative(html_body, subtype="html")

            if secure:
                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(host, port, timeout=15, context=context) as server:
                    server.login(user, password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=15) as server:
                    server.ehlo()
                    if server.has_extn("starttls"):
                        server.starttls(context=ssl.create_default_context())
                        server.ehlo()
                    server.login(user, password)
                    server.send_message(msg)

            logger.info(f"[SMTP] 이메일 발송 성공: {to_email} (host={host}:{port}, secure={secure})")
            return {
                "sent": True,
                "method": "smtp",
                "to": to_email,
                "message": f"SMTP 메일 서버를 통해 [{to_email}]로 훈련 이메일이 전송되었습니다."
            }
        except Exception as e:
            logger.error(f"[SMTP] 전송 실패: {str(e)}")
            return {
                "sent": False,
                "method": "smtp",
                "error": str(e),
                "message": f"SMTP 전송 중 오류 발생: {str(e)}"
            }

    # SMTP 미설정 시 모의 발송 (Simulation mode)
    logger.info(f"[Mailer Simulation] SMTP 설정 미완료로 모의 이메일 처리: {to_email}")
    return {
        "sent": True,
        "method": "simulation_mode",
        "to": to_email,
        "message": f"[모의 전송] SMTP 서버 미설정으로 모의 전송 처리되었습니다. (수신자: {to_email})"
    }


async def send_mail(
    to_email: str,
    target_name: str,
    subject: str,
    template_id: str = DEFAULT_TEMPLATE_ID,
    email_token: Optional[str] = None,
    is_simulation: bool = False,
    user_id: Optional[int] = None,
    redirect_url: Optional[str] = None,
    error_msg: Optional[str] = None,
) -> Dict[str, Any]:
    """
    비동기 트래킹 이메일 발송 함수 (고유 email_token 생성 및 1x1 트래킹 픽셀 포함 SMTP 발송)
    """
    base_url = settings.BASE_URL.rstrip("/")
    if not email_token:
        email_token = f"emt_{uuid.uuid4().hex}"

    html_body = render_email_template(
        target_name=target_name,
        target_email=to_email,
        base_url=base_url,
        email_token=email_token,
        template_id=template_id,
        is_preview=False,
        redirect_url=redirect_url,
        error_msg=error_msg,
    )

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

    # asyncio.to_thread로 SMTP 동기 발송 함수 실행
    result = await asyncio.to_thread(_send_smtp_sync, to_email, target_name, subject, html_body)
    result["domain"] = base_url
    result["email_token"] = email_token
    result["template_id"] = template_id
    return result
