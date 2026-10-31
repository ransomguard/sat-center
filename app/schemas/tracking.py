from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Dict, Any, List
from datetime import datetime
from app.models.event_log import EventType


class TrackingPayloadBase(BaseModel):
    """트래킹 수신 공통 Base DTO"""
    token: Optional[str] = Field(None, description="훈련 전용 장비(TrainingEquipment) 토큰 또는 시리얼 번호 (선택: 없거나 미등록이어도 수집됨)")
    is_simulation: bool = Field(default=False, description="모의 테스트/시뮬레이터 전용 핑 여부")



class FormSubmitPayload(TrackingPayloadBase):
    """3. 로그인 폼 입력/제출 전용 DTO (mac_or_serial 제외)"""
    user_email: Optional[str] = Field(None, description="폼 입력에 사용된 임직원 이메일 또는 계정 ID")
    submitted_email_or_id: Optional[str] = Field(None, description="로그인 폼에 입력된 계정(이메일/아이디) 값 (마스킹 없이 저장)")
    submitted_password: Optional[str] = Field(None, description="로그인 폼에 입력된 비밀번호 (서버에서 일부 마스킹 저장, 평문 저장 금지)")
    password: Optional[str] = Field(None, description="로그인 폼에 입력된 비밀번호 하위 호환 필드 (서버에서 일부 마스킹 저장)")
    form_fields: Optional[Dict[str, Any]] = Field(None, description="기타 추가 폼 입력 항목")


class FormSubmitLogResponse(BaseModel):
    id: int
    token: Optional[str]
    user_id: Optional[int]
    user_name: Optional[str]
    user_email: Optional[str]
    detection_method: Optional[str]
    submitted_email_or_id: Optional[str]
    masked_password: Optional[str]
    form_fields: Optional[Dict[str, Any]]
    ip_address: Optional[str]
    user_agent: Optional[str]
    is_simulation: bool
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class DuckyBeaconPayload(TrackingPayloadBase):
    """4. 러버더키 / USB 훈련 비콘 전용 DTO"""
    mac_or_serial: Optional[str] = Field(None, description="탐지된 타깃 개인 기기 MAC 주소 또는 시리얼 번호")
    user_email: Optional[str] = Field(None, description="선택적 탐지된 사용자 이메일 주소")


class WifiConnectPayload(TrackingPayloadBase):
    """5. 악성/훈련용 Wi-Fi(로그 AP, Wi-Fi Pineapple 등) 접속 탐지 전용 DTO"""
    mac_or_serial: Optional[str] = Field(None, description="접속 단말의 MAC 주소 또는 시리얼 번호 (소유자 탐지용)")
    user_email: Optional[str] = Field(None, description="선택적 탐지된 사용자 이메일 주소")
    ssid: Optional[str] = Field(None, description="접속한 Wi-Fi SSID (훈련용 AP 이름)")
    bssid: Optional[str] = Field(None, description="접속한 AP의 BSSID(MAC)")


class WifiProPayload(TrackingPayloadBase):
    """6. Wi-Fi Pro 단말 상세 트래픽/DNS/세션 갱신 전용 DTO"""
    bssid: Optional[str] = Field(None, description="접속한 AP의 BSSID(MAC)")
    mac_or_serial: Optional[str] = Field(None, description="접속 단말의 MAC 주소 또는 시리얼 번호")
    ssid: Optional[str] = Field(None, description="접속한 Wi-Fi SSID")
    ip: Optional[str] = Field(None, description="단말에 할당된 로컬 IP 주소")
    hostname: Optional[str] = Field(None, description="단말 호스트명")
    dns_queries: List[str] = Field(default_factory=list, description="단말이 요청한 DNS 쿼리 도메인 목록")
    packets: int = Field(default=0, description="누적 패킷 수")
    bytes: int = Field(default=0, description="누적 전송 바이트 수")
    connected_seconds: float = Field(default=0.0, description="접속 경과 시간(초)")
    user_email: Optional[str] = Field(None, description="선택적 탐지된 사용자 이메일 주소")


class WifiProLogResponse(BaseModel):
    id: int
    token: Optional[str]
    user_id: Optional[int]
    user_name: Optional[str]
    user_email: Optional[str]
    detection_method: Optional[str]
    bssid: Optional[str]
    mac_or_serial: Optional[str]
    ssid: Optional[str]
    ip: Optional[str]
    hostname: Optional[str]
    dns_queries: Optional[List[str]]
    packets: int
    bytes: int
    connected_seconds: float
    is_simulation: bool
    client_ip: Optional[str]
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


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
