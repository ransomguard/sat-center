from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Dict, Any
from datetime import datetime
from app.models.event_log import EventType


class TrackingPayloadBase(BaseModel):
    """트래킹 수신 공통 Base DTO"""
    token: str = Field(..., description="등록된 훈련 전용 장비(TrainingEquipment) 토큰 또는 시리얼 번호")
    is_simulation: bool = Field(default=False, description="모의 테스트/시뮬레이터 전용 핑 여부")


class EmailPixelPayload(TrackingPayloadBase):
    """1. 피싱 이메일 개봉 전용 DTO (mac_or_serial 제외)"""
    user_email: Optional[str] = Field(None, description="피싱 이메일 수신 임직원 이메일 주소")


class LinkClickPayload(TrackingPayloadBase):
    """2. 피싱 링크 클릭 전용 DTO (mac_or_serial 제외)"""
    user_email: Optional[str] = Field(None, description="피싱 링크를 클릭한 임직원 이메일 주소")


class FormSubmitPayload(TrackingPayloadBase):
    """3. 피싱 폼 입력/제출 전용 DTO (mac_or_serial 제외)"""
    user_email: Optional[str] = Field(None, description="폼 입력에 사용된 임직원 이메일 또는 계정 ID")


class DuckyBeaconPayload(TrackingPayloadBase):
    """4. 러버더키 / USB 훈련 비콘 전용 DTO"""
    mac_or_serial: Optional[str] = Field(None, description="탐지된 타깃 개인 기기 MAC 주소 또는 시리얼 번호")
    user_email: Optional[str] = Field(None, description="선택적 탐지된 사용자 이메일 주소")


# 하위 호환성을 위한 alias
TrackingPayload = DuckyBeaconPayload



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
