from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime
from app.models.device import DeviceType


class DeviceCreate(BaseModel):
    device_name: str = Field(..., description="기기 명칭 (예: 홍길동 업무용 랩탑, 스마트폰)")
    device_type: DeviceType = Field(default=DeviceType.PC, description="기기 유형 (pc, laptop, mobile, tablet, usb_beacon, other)")
    os_info: Optional[str] = Field(None, description="OS 버젼/환경 (예: Windows 11, iOS 17)")
    mac_address: Optional[str] = Field(None, description="MAC 주소 (예: 00:1B:44:11:3A:B7)")
    serial_number: Optional[str] = Field(None, description="고유 시리얼 번호 (예: SN-2026-001)")
    ipv4_address: Optional[str] = Field(None, description="IPv4 주소 (예: 192.168.1.100)")
    ipv6_address: Optional[str] = Field(None, description="IPv6 주소 (예: fe80::1)")


class DeviceUpdate(BaseModel):
    """개인/업무용 기기 정보 수정 (부분 업데이트 - 전달된 필드만 반영)"""
    device_name: Optional[str] = Field(None, description="기기 명칭")
    device_type: Optional[DeviceType] = Field(None, description="기기 유형")
    os_info: Optional[str] = Field(None, description="OS 버젼/환경")
    mac_address: Optional[str] = Field(None, description="MAC 주소")
    serial_number: Optional[str] = Field(None, description="고유 시리얼 번호")
    ipv4_address: Optional[str] = Field(None, description="IPv4 주소")
    ipv6_address: Optional[str] = Field(None, description="IPv6 주소")


class DeviceResponse(BaseModel):
    id: int
    user_id: int
    device_name: str
    device_type: DeviceType
    os_info: Optional[str]
    mac_address: Optional[str]
    serial_number: Optional[str]
    ipv4_address: Optional[str]
    ipv6_address: Optional[str]
    device_token: str
    registered_at: datetime

    model_config = ConfigDict(from_attributes=True)
