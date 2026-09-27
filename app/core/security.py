import secrets
import hmac
import hashlib
from app.core.config import settings


def generate_tracking_token(length: int = 16) -> str:
    """캠페인 대상자 고유 추적 토큰 생성"""
    return secrets.token_urlsafe(length)


def verify_beacon_secret(token: str) -> bool:
    """러버더키/USB 비콘 시크릿 토큰 일치 여부 검증 (Timing attack 방지)"""
    return hmac.compare_digest(token, settings.BEACON_SECRET_TOKEN)


def mask_sensitive_data(value: str) -> str:
    """
    피싱 폼 입력값 수집 시 민감 정보(비밀번호 등) 식별 마스킹
    예: 'password123!' -> 'pa*********'
    """
    if not value:
        return "[EMPTY]"
    length = len(value)
    if length <= 2:
        return "*" * length
    return value[:2] + "*" * (length - 2)
