from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime
from app.models.device import DeviceType


class DeviceCreate(BaseModel):
    device_name: str = Field(..., description="기기 명칭 (예: 홍길동 업무용 랩탑, 스마트폰)")
    device_type: DeviceType = Field(default=DeviceType.PC, description="기기 유형 (pc, laptop, mobile, tablet, usb_beacon, other)")
    os_info: Optional[str] = Field(None, description="OS 버젼/환경 (예: Windows 11, iOS 17)")
    mac_or_serial: Optional[str] = Field(None, description="MAC 주소 또는 고유 시리얼 번호")


class DeviceResponse(BaseModel):
    id: int
    user_id: int
    device_name: str
    device_type: DeviceType
    os_info: Optional[str]
    mac_or_serial: Optional[str]
    device_token: str
    registered_at: datetime

    model_config = ConfigDict(from_attributes=True)
