from pydantic import BaseModel, EmailStr, Field, ConfigDict
from typing import Optional, List
from datetime import datetime
from app.schemas.device import DeviceResponse


class UserCreate(BaseModel):
    email: EmailStr
    name: str
    position: Optional[str] = None
    department_name: Optional[str] = None


class UserUpdate(BaseModel):
    """사용자 정보 수정 (부분 업데이트 - 전달된 필드만 반영)"""
    email: Optional[EmailStr] = None
    name: Optional[str] = None
    position: Optional[str] = None
    department_name: Optional[str] = None


class UserResponse(BaseModel):
    id: int
    email: str
    name: str
    position: Optional[str]
    department_id: Optional[int]
    security_score: int = 100
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserDetailResponse(UserResponse):
    devices: List[DeviceResponse] = []
