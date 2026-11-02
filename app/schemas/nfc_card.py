from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class CustomLinkItem(BaseModel):
    label: str = Field(..., description="링크 표시명 (예: GitHub, LinkedIn)")
    icon: Optional[str] = Field("fa-solid fa-link", description="FontAwesome 아이콘 클래스")
    url: str = Field(..., description="연결될 실제 URL")


class NfcCardBase(BaseModel):
    card_title: str = Field("대표 디지털 명함", description="관리용 명함 식별명")
    equipment_id: Optional[int] = Field(None, description="연동할 훈련 장비 ID (선택)")
    device_token: Optional[str] = Field(None, description="장비 식별 토큰 (미입력 시 장비 토큰 또는 신규 발급)")

    # 주요 커스텀 정보
    name: str = Field(..., description="이름")
    english_name: Optional[str] = Field(None, description="영문명")
    company: str = Field("RansomGuard", description="회사/조직명")
    department: Optional[str] = Field(None, description="부서")
    position: Optional[str] = Field(None, description="직책/직급")
    phone: Optional[str] = Field(None, description="전화번호")
    email: Optional[str] = Field(None, description="이메일")
    address: Optional[str] = Field(None, description="주소")
    photo_url: Optional[str] = Field(None, description="상단 배너/인물 사진 URL")
    bio: Optional[str] = Field(None, description="한줄 소개/슬로건")
    theme_color: str = Field("#38bdf8", description="핵심 하이라이트 포인트 컬러 (HEX)")
    custom_links: List[CustomLinkItem] = Field(default_factory=list, description="커스텀 링크 목록")


class NfcCardCreate(NfcCardBase):
    pass


class NfcCardUpdate(BaseModel):
    card_title: Optional[str] = None
    equipment_id: Optional[int] = None
    name: Optional[str] = None
    english_name: Optional[str] = None
    company: Optional[str] = None
    department: Optional[str] = None
    position: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    photo_url: Optional[str] = None
    bio: Optional[str] = None
    theme_color: Optional[str] = None
    custom_links: Optional[List[CustomLinkItem]] = None


class NfcCardResponse(NfcCardBase):
    id: int
    created_at: datetime
    updated_at: datetime
    tag_url: Optional[str] = None
    equipment_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

