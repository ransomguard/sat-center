from sqlalchemy import String, Integer, DateTime, ForeignKey, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional
from app.core.database import Base


class FormSubmitLog(Base):
    """
    로그인/피싱 폼 제출(/api/v1/track/submit) 시 입력된 계정(이메일/아이디, 마스킹 없음)과
    비밀번호(일부 마스킹) 및 기타 폼 입력값을 별도 저장하는 상세 로그.
    - 대시보드 메인 이벤트 피드(EventLog) 및 KPI 집계에는 직접 노출되지 않는다.
    - form_submit 이벤트를 클릭했을 때 해당 폼 제출의 상세 입력 내역 목록으로 조회된다.
    """
    __tablename__ = "form_submit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    token: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)

    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    user_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    user_email: Mapped[Optional[str]] = mapped_column(String(255), index=True, nullable=True)
    detection_method: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    submitted_email_or_id: Mapped[Optional[str]] = mapped_column(String(255), index=True, nullable=True)
    masked_password: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    form_fields: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)

    user: Mapped[Optional["User"]] = relationship("User")

