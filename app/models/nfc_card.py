from sqlalchemy import String, Integer, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.core.database import Base


class NfcCard(Base):
    __tablename__ = "nfc_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    card_title: Mapped[str] = mapped_column(String(100), default="대표 디지털 명함")
    
    # 훈련 장비(TrainingEquipment) 연동 및 장비 식별 토큰
    equipment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("training_equipments.id", ondelete="SET NULL"), nullable=True, index=True)
    device_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    # 주요 명함 정보 (커스텀 가능 항목)
    name: Mapped[str] = mapped_column(String(100))                                 # 이름 (예: 홍길동)
    english_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True) # 영문명 (예: Gildong Hong)
    company: Mapped[str] = mapped_column(String(150), default="RansomGuard")       # 회사/조직명
    department: Mapped[Optional[str]] = mapped_column(String(100), nullable=True) # 부서
    position: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)   # 직책/직급 (예: 수석 연구원)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)       # 전화번호
    email: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)      # 이메일
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)    # 주소
    photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)  # 상단 배너/인물 사진 URL
    bio: Mapped[Optional[str]] = mapped_column(Text, nullable=True)               # 한줄 소개/슬로건
    theme_color: Mapped[str] = mapped_column(String(30), default="#38bdf8")       # 핵심 하이라이트 포인트 컬러

    # 커스텀 링크 목록: [{"label": "GitHub", "icon": "fa-brands fa-github", "url": "https://..."}, ...]
    custom_links: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    equipment: Mapped[Optional["TrainingEquipment"]] = relationship("TrainingEquipment")

