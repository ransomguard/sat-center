from sqlalchemy import String, Integer, DateTime, ForeignKey, func, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional
from app.core.database import Base


class EmailDispatch(Base):
    """
    훈련 이메일 전송 이력 및 고유 트래킹 토큰(email_token) 매핑 ORM 모델
    """
    __tablename__ = "email_dispatches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email_token: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)

    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    # 소속 캠페인 (단건 테스트 발송은 NULL). 발송된 이메일 1통 = 캠페인 타깃 1건
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id"), nullable=True, index=True)
    target_email: Mapped[str] = mapped_column(String(255), index=True)
    target_name: Mapped[str] = mapped_column(String(100))
    template_id: Mapped[str] = mapped_column(String(100), default="naver_new_env_login")
    subject: Mapped[str] = mapped_column(String(255))

    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    status: Mapped[str] = mapped_column(String(50), default="sent")
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), index=True)

    user: Mapped[Optional["User"]] = relationship("User")
    campaign: Mapped[Optional["Campaign"]] = relationship("Campaign", back_populates="dispatches")
