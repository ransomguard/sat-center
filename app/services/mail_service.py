from app.core.config import settings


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
