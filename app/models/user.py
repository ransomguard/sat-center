from sqlalchemy import String, Integer, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import List, Optional
from app.core.database import Base


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    users: Mapped[List["User"]] = relationship("User", back_populates="department")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    position: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"), nullable=True)
    security_score: Mapped[int] = mapped_column(Integer, default=0)
    # 관리자 여부 (센터 운영자 계정)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # 로그인/비밀번호: 생성 시 임시 비밀번호 발급 → 최초 로그인 시 변경 강제
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # 임시 비밀번호 평문: 아직 변경하지 않은 동안만 보관(관리자 대시보드 열람용).
    # 값이 있으면 "임시 비밀번호 상태(최초 로그인 변경 필요)", 변경 완료 시 NULL.
    temp_password: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    department: Mapped[Optional["Department"]] = relationship("Department", back_populates="users")
    event_logs: Mapped[List["EventLog"]] = relationship("EventLog", back_populates="user")
    devices: Mapped[List["Device"]] = relationship("Device", back_populates="user", cascade="all, delete-orphan")
