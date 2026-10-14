from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator
from typing import Optional, List
from datetime import datetime
from app.schemas.device import DeviceResponse
from app.core.security import normalize_email


class UserCreate(BaseModel):
    email: EmailStr
    name: str
    position: Optional[str] = None
    department_name: Optional[str] = None
    is_admin: bool = False

    # 이메일 형식(@ 포함)이 아니면 기본 도메인을 붙여 정상 처리 (EmailStr 검증 전에 보정)
    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, v):
        return normalize_email(v)


class UserUpdate(BaseModel):
    """사용자 정보 수정 (부분 업데이트 - 전달된 필드만 반영)"""
    email: Optional[EmailStr] = None
    name: Optional[str] = None
    position: Optional[str] = None
    department_name: Optional[str] = None
    is_admin: Optional[bool] = False

    # 이메일 형식(@ 포함)이 아니면 기본 도메인을 붙여 정상 처리 (EmailStr 검증 전에 보정)
    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, v):
        return normalize_email(v)


class PasswordSet(BaseModel):
    """관리자가 사용자 비밀번호를 직접 설정 (임시 비밀번호 해제, 최초 로그인 변경 불필요)"""
    password: str = Field(..., min_length=8, description="새 비밀번호 (8자 이상)")


class UserResponse(BaseModel):
    id: int
    email: str
    name: str
    position: Optional[str]
    department_id: Optional[int]
    security_score: int = 0
    is_admin: bool = False
    # 값이 있으면 '임시 비밀번호 상태(최초 로그인 변경 필요)'. 변경 완료 시 None.
    temp_password: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserDetailResponse(UserResponse):
    devices: List[DeviceResponse] = []
