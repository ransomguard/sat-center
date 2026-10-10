from enum import Enum
from pydantic import BaseModel, Field
from typing import Optional


class EmailTemplateID(str, Enum):
    NAVER_NEW_ENV_LOGIN = "naver_new_env_login"
    KAKAO_NEW_ENV_LOGIN = "kakao_password_changed"


class SendEmailRequest(BaseModel):
    user_id: Optional[int] = Field(None, description="등록된 사용자(User.id) 선택적 ID")
    target_email: Optional[str] = Field(None, description="수신자 이메일 주소 (user_id 미지정 시 직접 입력)")
    target_name: Optional[str] = Field("임직원", description="수신자 이름 (기본값: 임직원)")
    template_id: EmailTemplateID = Field(
        EmailTemplateID.NAVER_NEW_ENV_LOGIN,
        description="선택된 이메일 템플릿 Enum ID"
    )
    subject: str = Field("[보안 훈련] 이메일 발송", description="이메일 제목")
    is_simulation: bool = Field(False, description="시뮬레이션 모드 전용 핑 여부")


class SendEmailResponse(BaseModel):
    status: str
    sent: bool
    method: str
    to: str
    email_token: str = Field(..., description="자동 생성된 고유 이메일 트래킹 식별자 (email_token)")
    template_id: Optional[EmailTemplateID] = EmailTemplateID.NAVER_NEW_ENV_LOGIN
    message: str

