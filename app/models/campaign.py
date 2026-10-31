from sqlalchemy import String, Integer, DateTime, Text, Enum, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import List, Optional
import enum
from app.core.database import Base


class CampaignStatus(str, enum.Enum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    COMPLETED = "completed"


class MailTemplate(Base):
    __tablename__ = "mail_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(255))
    sender_name: Mapped[str] = mapped_column(String(100))
    sender_email: Mapped[str] = mapped_column(String(255))
    body_html: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    campaigns: Mapped[List["Campaign"]] = relationship("Campaign", back_populates="template")


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 대상 지정 방식: "all"(전 직원) | "departments"(부서) | "users"(직원)
    target_type: Mapped[str] = mapped_column(String(20), default="all")
    # target_type에 따른 참조값: 부서명 리스트 또는 User.id 리스트
    target_refs: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    # 사람이 읽기 위한 대상 요약 (예: "전체", "개발1팀, 인사팀", "3명 지정")
    target_department: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    template_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # 훈련 랜딩 페이지 또는 피싱 성공 후 이동시킬 리다이렉트 URL (선택)
    redirect_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # 로그인 폼 제출 시 사용자에게 표시할 에러 안내 문구 (선택, 미설정 시 기본값 적용)
    error_msg: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[CampaignStatus] = mapped_column(Enum(CampaignStatus), default=CampaignStatus.DRAFT)
    template_id: Mapped[Optional[int]] = mapped_column(ForeignKey("mail_templates.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    template: Mapped[Optional["MailTemplate"]] = relationship("MailTemplate", back_populates="campaigns")
    event_logs: Mapped[List["EventLog"]] = relationship("EventLog", back_populates="campaign")
    # 캠페인에 속한 발송 훈련용 이메일(타깃) 목록 (EmailDispatch = Campaign_Target 역할)
    dispatches: Mapped[List["EmailDispatch"]] = relationship(
        "EmailDispatch", back_populates="campaign"
    )
