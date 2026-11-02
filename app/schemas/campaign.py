from enum import Enum
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict, List, Union
from datetime import datetime
from app.models.campaign import CampaignStatus


class CampaignTargetType(str, Enum):
    ALL = "all"            # 전 직원
    DEPARTMENTS = "departments"  # 부서
    USERS = "users"        # 직원


class CampaignCreate(BaseModel):
    name: str
    description: Optional[str] = None
    # 대상 지정 방식 및 참조값
    target_type: CampaignTargetType = Field(CampaignTargetType.ALL, description="전체/부서/직원 중 대상 지정 방식")
    target_refs: List[Union[str, int]] = Field(default_factory=list, description="부서명 목록 또는 User.id 목록 (target_type이 all이면 무시)")
    # 이메일 템플릿 ID (예: naver_new_env_login)
    template_code: Optional[str] = Field(None, description="캠페인 메일 전송 시 사용할 훈련용 이메일 템플릿 ID")
    redirect_url: Optional[str] = Field(None, description="피싱 훈련 후 이동시킬 리다이렉트 URL (선택)")
    error_msg: Optional[str] = Field(None, description="피싱 폼 제출 시 표시할 에러 안내 문구 (선택, 미설정 시 기본값 적용)")


class CampaignUpdate(BaseModel):
    """캠페인 정보 수정 (부분 업데이트 - 전달된 필드만 반영)"""
    name: Optional[str] = None
    description: Optional[str] = None
    target_type: Optional[CampaignTargetType] = Field(None, description="전체/부서/직원 중 대상 지정 방식")
    target_refs: Optional[List[Union[str, int]]] = Field(None, description="부서명 목록 또는 User.id 목록")
    template_code: Optional[str] = Field(None, description="캠페인 메일 전송 시 사용할 훈련용 이메일 템플릿 ID")
    redirect_url: Optional[str] = Field(None, description="피싱 훈련 후 이동시킬 리다이렉트 URL (선택)")
    error_msg: Optional[str] = Field(None, description="피싱 폼 제출 시 표시할 에러 안내 문구 (선택, 미설정 시 기본값 적용)")


class CampaignStatusUpdate(BaseModel):
    status: CampaignStatus


class CampaignMetrics(BaseModel):
    """캠페인 단위 집계 지표 (타깃 기준 열람률/클릭률 등)"""
    total_targets: int = 0
    delivered: int = 0
    opened: int = 0
    clicked: int = 0
    submitted: int = 0
    open_rate: float = 0.0
    click_rate: float = 0.0
    submit_rate: float = 0.0


class CampaignResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    target_type: str
    target_refs: Optional[List[Union[str, int]]] = None
    target_department: Optional[str]
    template_code: Optional[str]
    redirect_url: Optional[str] = None
    error_msg: Optional[str] = None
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
    usb_drop_count: int = 0  # USB 드롭 파일 열람 수집 건수
    wifi_connect_count: int = 0  # 악성/훈련용 Wi-Fi 접속 수집 건수
    nfc_tag_count: int = 0  # NFC 스마트 디지털 명함 태깅 수집 건수
    unregistered_events_count: int = 0  # 미등록 계정/기기 위협 수집 건수
    event_type_counts: Dict[str, int] = {} # 모든 위협 수집 유형별 동적 집계 맵
