from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator
from typing import Optional
from pathlib import Path

# 프로젝트 루트 (app/core/config.py -> core -> app -> <root>)
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    PROJECT_NAME: str = "RansomGuard Security Awareness Training Center"
    ENV: str = "development"
    DEBUG: bool = True
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = "change_this_to_a_secure_secret_key_in_production"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./sat_center.db"

    # Tracking & Beacon
    DOMAIN: str = "localhost:8000"
    BASE_URL: str = "http://localhost:8000"
    BEACON_SECRET_TOKEN: str = "rg_ducky_secret_beacon_2026"
    COMPANY_DOMAIN: Optional[str] = None
    SECURITY_EMAIL: Optional[str] = None

    @property
    def company_domain(self) -> str:
        """사내 대표 도메인 추출 (COMPANY_DOMAIN > DOMAIN > SMTP_SENDER_EMAIL > ADMIN_EMAIL 순)"""
        if self.COMPANY_DOMAIN and self.COMPANY_DOMAIN.strip():
            return self.COMPANY_DOMAIN.strip()
        
        # DOMAIN에서 포트(:8000 등) 제거
        domain = (self.DOMAIN or "").split(":")[0].strip()
        if domain and domain not in ("localhost", "127.0.0.1"):
            return domain
            
        # 이메일 설정들에서 도메인 추출
        for email in (self.SMTP_SENDER_EMAIL, self.ADMIN_EMAIL):
            if email and "@" in email:
                mail_domain = email.split("@", 1)[1].strip()
                if mail_domain and mail_domain not in ("local", "ransomguard.local"):
                    return mail_domain
                    
        return domain or "company.com"

    @property
    def security_contact_email(self) -> str:
        """사내 정보보안팀 대표/문의 이메일 주소"""
        if self.SECURITY_EMAIL and self.SECURITY_EMAIL.strip():
            return self.SECURITY_EMAIL.strip()
        return f"security@{self.company_domain}"

    # 사용자 탐지/로그인 쿠키. 쿠키 Domain은 settings.DOMAIN 앞에 "."을 붙여 유도한다
    # (메인 도메인 + 모든 서브도메인 공유). localhost/IP는 host-only로 처리됨.
    USER_COOKIE_NAME: str = "rg_uid"
    LOGIN_COOKIE_NAME: str = "rg_login"  # 현재 로그인한 사용자(email) 식별용

    # 서버 시작 시 관리자 계정이 없으면 자동 생성 (임시 비밀번호는 로그 출력)
    ADMIN_EMAIL: str = "admin@ransomguard.local"
    ADMIN_NAME: str = "센터 관리자"
    ADMIN_PASSWORD: str = ""  # 비어있으면 랜덤 문자열로 설정됨 (로그 출력)

    # 관리자가 직접 올린 QR 코드 이미지 저장 경로 (app 외부, 볼륨 마운트 권장)
    QR_STORAGE_DIR: str = str(BASE_DIR / "data" / "qrcodes")

    # SMTP Mail Server Settings
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 465
    SMTP_SECURE: bool = True
    SMTP_USER: Optional[str] = None
    SMTP_PASS: Optional[str] = None
    SMTP_SENDER_EMAIL: Optional[str] = None
    SMTP_SENDER_NAME: str = "보안인식훈련센터"

    TRUSTED_IPS: str = "127.0.0.0/8"  # 쉼표 또는 공백으로 구분된 IP 목록 (ex: "127.0.0.1 192.168.0.0/24")

    GOOGLE_OAUTH_CLIENT_ID: Optional[str] = None
    GOOGLE_OAUTH_CLIENT_SECRET: Optional[str] = None
    TOSSPAY_AMOUNT_BALANCE: Optional[int] = None
    TOSSPAY_AMOUNT_BANK: Optional[str] = None
    TOSSPAY_AMOUNT_ACCOUNT_NUMBER: Optional[str] = None

    @field_validator("TRUSTED_IPS", mode="before")
    @classmethod
    def parse_trusted_ips(cls, v):
        if not v or not str(v).strip():
            return "127.0.0.0/8"
        return v

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, v):
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            val = v.strip().lower()
            if val in ("true", "1", "t", "yes", "y", "debug", "development", "dev"):
                return True
            if val in ("false", "0", "f", "no", "n", "release", "production", "prod"):
                return False
        return True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
