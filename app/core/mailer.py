import asyncio
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List
import mailtrap as mt
from jinja2 import Environment, FileSystemLoader

from app.core.config import settings

logger = logging.getLogger("sat_center.mailer")

AVAILABLE_TEMPLATES: List[Dict[str, str]] = [
    {
        "id": "security_notice",
        "type": "phishing",
        "name": "[보안공지] 긴급 계정 보안 인증",
        "file": "phishing/security_notice.html",
        "default_subject": "[긴급] 사내 계정 보안 인증 업데이트"
    },
    {
        "id": "hr_salary_update",
        "type": "phishing",
        "name": "[인사팀] 성과급 및 연봉 조정 내역 안내",
        "file": "phishing/hr_salary_update.html",
        "default_subject": "[인사팀] 2026년 상반기 성과급 및 연봉 조정 내역 안내"
    },
    {
        "id": "security_incident_warning",
        "type": "phishing",
        "name": "[보안경고] 해외 비정상 접속 시도 감지",
        "file": "phishing/security_incident_warning.html",
        "default_subject": "[보안경고] 해외 미승인 로그인 시도 감지 및 즉시 차단 안내"
    },
    {
        "id": "campaign_annual_training",
        "type": "campaign",
        "name": "[캠페인] 2026 정기 사내 보안 교육 훈련공지",
        "file": "campaigns/campaign_annual_training.html",
        "default_subject": "[보안 훈련 캠페인] 2026년 사내 보안 인식 점검 안내"
    },
    {
        "id": "campaign_quarterly_survey",
        "type": "campaign",
        "name": "[캠페인] 전사 보안 인식 평가 및 점검",
        "file": "campaigns/campaign_quarterly_survey.html",
        "default_subject": "[캠페인] 전사 임직원 보안 인식 자가점검 및 설문"
    },
    {
        "id": "campaign_incident_drill",
        "type": "campaign",
        "name": "[캠페인] 긴급 랜섬웨어 전파 대응 도모 훈련",
        "file": "campaigns/campaign_incident_drill.html",
        "default_subject": "[캠페인] 랜섬웨어 전파 차단 및 긴급 침해사고 대응 훈련"
    }
]

# Jinja2 Environment 초기화 (templates/emails 하위)
EMAIL_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "emails"
email_jinja_env = Environment(loader=FileSystemLoader(EMAIL_TEMPLATES_DIR), autoescape=True)


def get_available_templates(template_type: Optional[str] = None) -> List[Dict[str, str]]:
    if template_type and template_type != "all":
        return [t for t in AVAILABLE_TEMPLATES if t.get("type") == template_type]
    return AVAILABLE_TEMPLATES


def get_template_path(template_id: str = "security_notice") -> Path:
    base_dir = Path(__file__).resolve().parent.parent
    tmpl_file = AVAILABLE_TEMPLATES[0]["file"]
    for tmpl in AVAILABLE_TEMPLATES:
        if tmpl["id"] == template_id:
            tmpl_file = tmpl["file"]
            break
    return base_dir / "templates" / "emails" / tmpl_file


def render_phishing_email_html(
    target_name: str,
    domain: str,
    email_token: str,
    template_id: str = "security_notice",
    include_pixel_img: bool = False
) -> str:
    """
    선택된 이메일 템플릿(templates/emails/*.html)을 Jinja2 context를 활용하여 렌더링
    """
    base_url = domain.rstrip("/")
    tmpl_info = next((t for t in AVAILABLE_TEMPLATES if t["id"] == template_id), AVAILABLE_TEMPLATES[0])
    tmpl_filename = tmpl_info["file"]

    template = email_jinja_env.get_template(tmpl_filename)
    html_content = template.render(
        TARGET_NAME=target_name,
        DOMAIN=base_url,
        EMAIL_TOKEN=email_token
    )

    if include_pixel_img:
        # 개봉 트래킹 픽셀 <img> 임베딩 (모든 이메일에 </body> 직전 자동 삽입)
        pixel_url = f"{base_url}/api/v1/track/pixel?email_token={email_token}&template_id={template_id}"
        pixel_img_tag = f'<img src="{pixel_url}" width="1" height="1" alt="" style="display:none; visibility:hidden; width:0; height:0;" />'
        if "</body>" in html_content:
            html_content = html_content.replace("</body>", f"{pixel_img_tag}\n</body>")
        else:
            html_content += f"\n{pixel_img_tag}"

    return html_content


def _send_mailtrap_sdk_sync(
    to_email: str,
    target_name: str,
    subject: str,
    html_body: str
) -> Dict[str, Any]:
    """
    Mailtrap 공식 SDK(mailtrap)를 이용한 이메일 동기 발송 유틸리티 (asyncio.to_thread로 실행)
    """
    token = settings.MAILTRAP_API_TOKEN
    sender_email = settings.MAILTRAP_SENDER_EMAIL or "hello@demomailtrap.co"
    sender_name = settings.MAILTRAP_SENDER_NAME or "보안인식훈련센터"

    if token:
        try:
            mail = mt.Mail(
                sender=mt.Address(email=sender_email, name=sender_name),
                to=[mt.Address(email=to_email, name=target_name)],
                subject=subject,
                html=html_body,
                category="Security Awareness Training"
            )
            client = mt.MailtrapClient(token=token)
            response = client.send(mail)

            logger.info(f"[Mailtrap SDK] 이메일 발송 성공: {to_email}, Response: {response}")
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


async def send_phishing_email(
    to_email: str,
    target_name: str,
    subject: str,
    template_id: str = "security_notice",
    email_token: Optional[str] = None,
    is_simulation: bool = False
) -> Dict[str, Any]:
    """
    비동기 트래킹 이메일 발송 함수 (고유 email_token 생성 및 Mailtrap SDK 지원)
    """
    base_url = settings.BASE_URL.rstrip("/")
    if not email_token:
        email_token = f"emt_{uuid.uuid4().hex}"
    
    # 훈련 이메일 전용 고유 트래킹 URL (email_token 쿼리 파라미터 적용)
    click_url = f"{base_url}/api/v1/track/click?email_token={email_token}"
    pixel_url = f"{base_url}/api/v1/track/pixel?email_token={email_token}"

    html_body = render_phishing_email_html(
        target_name=target_name,
        domain=base_url,
        email_token=email_token,
        template_id=template_id,
        include_pixel_img=is_simulation  # 시뮬레이션 모드에서는 픽셀 URL을 #으로 처리
    )

    if is_simulation:
        return {
            "sent": True,
            "method": "simulation_mode",
            "to": to_email,
            "email_token": email_token,
            "template_id": template_id,
            "domain": base_url,
            "click_url": click_url,
            "pixel_url": pixel_url,
            "message": f"[시뮬레이션] 모의 이메일 전송이 완결되었습니다. (수신자: {to_email}, email_token: {email_token})"
        }

    # asyncio.to_thread로 Mailtrap SDK 발송 함수 실행
    result = await asyncio.to_thread(_send_mailtrap_sdk_sync, to_email, target_name, subject, html_body)
    result["domain"] = base_url
    result["email_token"] = email_token
    result["template_id"] = template_id
    result["click_url"] = click_url
    result["pixel_url"] = pixel_url
    return result
