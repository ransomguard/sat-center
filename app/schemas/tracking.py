from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Dict, Any
from datetime import datetime
from app.models.event_log import EventType


class TrackingPayload(BaseModel):
    """트래킹 수신 통합 Body DTO (훈련 장비 토큰 및 사용자/기기 식별자 4개 필드)"""
    token: str = Field(..., description="등록된 훈련 전용 장비(TrainingEquipment) 토큰 또는 시리얼 번호")
    is_simulation: bool = Field(default=False, description="모의 테스트/시뮬레이터 전용 핑 여부")
    user_email: Optional[str] = Field(None, description="선택적 탐지된 사용자 이메일 주소")
    mac_or_serial: Optional[str] = Field(None, description="선택적 탐지된 대상 개인 기기 MAC 주소 또는 시리얼 번호")


class EventLogResponse(BaseModel):
    id: int
    event_type: EventType
    token: Optional[str]
    user_id: Optional[int]
    campaign_id: Optional[int]
    is_simulation: bool
    ip_address: Optional[str]
    user_agent: Optional[str]
    payload_details: Optional[Dict[str, Any]]
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)
