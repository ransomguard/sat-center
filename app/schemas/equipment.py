from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime
from app.models.equipment import EquipmentType


class EquipmentCreate(BaseModel):
    equipment_name: str = Field(..., description="훈련 장비명 (예: 보안팀 훈련용 러버더키 1호)")
    equipment_type: EquipmentType = Field(default=EquipmentType.RUBBER_DUCKY, description="장비 유형 (rubber_ducky, usb_drop, wifi_pineapple, nfc_card, other)")
    serial_number: Optional[str] = Field(None, description="장비 고유 시리얼 번호")
    description: Optional[str] = Field(None, description="장비 세부 설명 및 용도")
    created_by_user_id: Optional[int] = Field(None, description="장비를 추가/등록한 관리자 사용자 ID")


class EquipmentUpdate(BaseModel):
    """최상위 훈련 전용 장비 정보 수정 (부분 업데이트 - 전달된 필드만 반영)"""
    equipment_name: Optional[str] = Field(None, description="훈련 장비명")
    equipment_type: Optional[EquipmentType] = Field(None, description="장비 유형")
    serial_number: Optional[str] = Field(None, description="장비 고유 시리얼 번호")
    description: Optional[str] = Field(None, description="장비 세부 설명 및 용도")
    created_by_user_id: Optional[int] = Field(None, description="장비를 추가/등록한 관리자 사용자 ID")


class EquipmentResponse(BaseModel):
    id: int
    equipment_name: str
    equipment_type: EquipmentType
    serial_number: Optional[str]
    device_token: str
    description: Optional[str]
    created_by_user_id: Optional[int]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
