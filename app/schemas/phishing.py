from enum import Enum
from pydantic import BaseModel, Field
from typing import Optional


class PhishingTemplateID(str, Enum):
    SECURITY_NOTICE = "security_notice"
    HR_SALARY_UPDATE = "hr_salary_update"
    SECURITY_INCIDENT_WARNING = "security_incident_warning"


class SendPhishingEmailRequest(BaseModel):
    user_id: Optional[int] = Field(None, description="등록된 사용자(User.id) 선택적 ID")
    target_email: Optional[str] = Field(None, description="수신자 이메일 주소 (user_id 미지정 시 직접 입력)")
    target_name: Optional[str] = Field("임직원", description="수신자 이름 (기본값: 임직원)")
    template_id: PhishingTemplateID = Field(
        PhishingTemplateID.SECURITY_NOTICE,
        description="선택된 피싱 메일 템플릿 Enum ID (security_notice, hr_salary_update, security_incident_warning)"
    )
    subject: str = Field("[긴급] 사내 계정 보안 인증 업데이트", description="피싱 이메일 제목")
    is_simulation: bool = Field(False, description="시뮬레이션 모드 전용 핑 여부")


class SendPhishingEmailResponse(BaseModel):
    status: str
    sent: bool
    method: str
    to: str
    email_token: str = Field(..., description="자동 생성된 고유 이메일 트래킹 식별자 (email_token)")
    template_id: Optional[PhishingTemplateID] = PhishingTemplateID.SECURITY_NOTICE
    click_url: Optional[str] = None
    pixel_url: Optional[str] = None
    message: str
