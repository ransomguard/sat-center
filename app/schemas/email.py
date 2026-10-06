from enum import Enum
from pydantic import BaseModel, Field
from typing import Optional, Union

from app.schemas.phishing import (
    PhishingTemplateID,
    SendPhishingEmailRequest,
    SendPhishingEmailResponse
)
from app.schemas.campaign import (
    CampaignTemplateID,
    SendCampaignEmailRequest,
    SendCampaignEmailResponse
)


class EmailTemplateID(str, Enum):
    """공통 이메일 템플릿 ID (피싱 템플릿 및 캠페인 템플릿 통합 Enum)"""
    # Phishing Templates
    SECURITY_NOTICE = "security_notice"
    HR_SALARY_UPDATE = "hr_salary_update"
    SECURITY_INCIDENT_WARNING = "security_incident_warning"

    # Campaign Templates
    CAMPAIGN_ANNUAL_TRAINING = "campaign_annual_training"
    CAMPAIGN_QUARTERLY_SURVEY = "campaign_quarterly_survey"
    CAMPAIGN_INCIDENT_DRILL = "campaign_incident_drill"


class TemplateTypeFilter(str, Enum):
    ALL = "all"
    PHISHING = "phishing"
    CAMPAIGN = "campaign"


class SendEmailRequest(BaseModel):
    user_id: Optional[int] = Field(None, description="등록된 사용자(User.id) 선택적 ID")
    target_email: Optional[str] = Field(None, description="수신자 이메일 주소 (user_id 미지정 시 직접 입력)")
    target_name: Optional[str] = Field("임직원", description="수신자 이름 (기본값: 임직원)")
    template_id: EmailTemplateID = Field(
        EmailTemplateID.SECURITY_NOTICE,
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
    template_id: Optional[EmailTemplateID] = EmailTemplateID.SECURITY_NOTICE
    click_url: Optional[str] = None
    pixel_url: Optional[str] = None
    message: str

