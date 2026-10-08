import secrets
import hmac
import hashlib
from typing import Any, Optional
from app.core.config import settings


def get_client_ip(request: Any) -> Optional[str]:
    """
    실제 클라이언트 IP를 추출합니다.

    Caddy/Nginx 등 역방향 프록시 뒤에서는 request.client.host가 프록시 컨테이너 IP(예: 172.18.0.2)로
    기록되므로, 프록시가 전달하는 X-Forwarded-For / X-Real-IP 헤더를 사용합니다.

    - X-Forwarded-For: "client, proxy1, proxy2" 형식이며, 프록시는 자신이 직접 관측한 피어의 IP를
      목록 **맨 뒤**에 추가합니다. 따라서 **가장 오른쪽 항목 = 프록시(Caddy)가 실제로 본 연결 IP**이며
      클라이언트가 임의로 앞쪽에 끼워 넣은 값에 영향받지 않습니다.
      → Caddy가 엣지인 현재 구성에서는 가장 오른쪽 = 실제 클라이언트 IP.
      (주의: Caddy 앞에 또 다른 프록시(예: Cloudflare 프록시 모드)가 생기면 가장 오른쪽은 그 앞단
       프록시 IP가 되므로, 그때는 CF-Connecting-IP 등 신뢰 헤더로 전환 필요)
    - 헤더가 없으면 request.client.host로 폴백.
    """
    xff = request.headers.get("x-forwarded-for")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]  # 가장 오른쪽 = 프록시가 직접 관측한 피어 IP
    real = request.headers.get("x-real-ip")
    if real and real.strip():
        return real.strip()
    return request.client.host if request.client else None


def generate_tracking_token(length: int = 16) -> str:
    """고유 추적 토큰 생성"""
    return secrets.token_urlsafe(length)


def verify_beacon_secret(token: str) -> bool:
    """러버더키/USB 비콘 시크릿 토큰 일치 여부 검증 (Timing attack 방지)"""
    return hmac.compare_digest(token, settings.BEACON_SECRET_TOKEN)


def mask_sensitive_data(value: str) -> str:
    """
    로그인 폼 입력값 수집 시 민감 정보(비밀번호 등) 식별 마스킹
    예: 'password123!' -> 'pa*********'
    """
    if not value:
        return "[EMPTY]"
    length = len(value)
    if length <= 2:
        return "*" * length
    return value[:2] + "*" * (length - 2)

def mask_email(value: str) -> str:
    """
    이메일 주소 마스킹
    예: 'user@example.com' -> 'us**'
    """
    email_id = value.split("@")[0]
    if not email_id:
        return ""

    email_id_length = len(email_id)
    masked_email = f"{email_id[:email_id_length//2]}{"*" * email_id_length}" if email_id else None
    return masked_email
