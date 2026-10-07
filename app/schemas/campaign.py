from enum import Enum
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict
from datetime import datetime
from app.models.campaign import CampaignStatus


class CampaignTemplateID(str, Enum):
    CAMPAIGN_ANNUAL_TRAINING = "campaign_annual_training"
    CAMPAIGN_QUARTERLY_SURVEY = "campaign_quarterly_survey"
    CAMPAIGN_INCIDENT_DRILL = "campaign_incident_drill"


class SendCampaignEmailRequest(BaseModel):
    user_id: Optional[int] = Field(None, description="등록된 사용자(User.id) 선택적 ID")
    target_email: Optional[str] = Field(None, description="수신자 이메일 주소")
    target_name: Optional[str] = Field("임직원", description="수신자 이름")
    template_id: CampaignTemplateID = Field(
        CampaignTemplateID.CAMPAIGN_ANNUAL_TRAINING,
        description="선택된 캠페인 이메일 템플릿 ID"
    )
    subject: str = Field("[보안 훈련 캠페인] 사내 보안 인식 점검 안내", description="캠페인 이메일 제목")
    is_simulation: bool = Field(False, description="시뮬레이션 모드 전용 핑 여부")


class SendCampaignEmailResponse(BaseModel):
    status: str
    sent: bool
    method: str
    to: str
    email_token: str
    template_id: Optional[CampaignTemplateID] = CampaignTemplateID.CAMPAIGN_ANNUAL_TRAINING
    message: str



class CampaignCreate(BaseModel):
    name: str
    description: Optional[str] = None
    target_department: Optional[str] = "전체"
    # 미끼로 사용할 피싱 이메일 템플릿 ID (예: security_notice)
    template_code: Optional[str] = Field(None, description="캠페인 미끼로 사용할 피싱 이메일 템플릿 ID")


class CampaignStatusUpdate(BaseModel):
    status: CampaignStatus


class CampaignMetrics(BaseModel):
    """캠페인 단위 집계 지표 (타깃 기준 열람률/클릭률 등)"""
    total_targets: int = 0
    delivered: int = 0
    opened: int = 0
    clicked: int = 0
    submitted: int = 0
    reported: int = 0
    open_rate: float = 0.0
    click_rate: float = 0.0
    submit_rate: float = 0.0


class CampaignResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    target_department: Optional[str]
    template_code: Optional[str]
    status: CampaignStatus
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    metrics: Optional[CampaignMetrics] = None

    model_config = ConfigDict(from_attributes=True)


class CampaignLaunchResult(BaseModel):
    """캠페인 실행(Launch) 결과 요약"""
    campaign_id: int
    status: CampaignStatus
    target_count: int
    sent_count: int
    failed_count: int
    message: str


class StatsOverview(BaseModel):
    total_campaigns: int
    total_users: int
    total_devices: int
    total_equipments: int
    total_events: int
    email_open_count: int
    link_click_count: int
    form_submit_count: int
    ducky_beacon_count: int
    unregistered_events_count: int = 0  # 미등록 계정/기기 위협 수집 건수
    event_type_counts: Dict[str, int] = {} # 모든 위협 수집 유형별 동적 집계 맵
