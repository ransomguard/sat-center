from sqlalchemy import String, Integer, DateTime, Text, Enum, ForeignKey, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional
import enum
from app.core.database import Base


class EventType(str, enum.Enum):
    EMAIL_OPEN = "email_open"
    LINK_CLICK = "link_click"
    QR_SCAN = "qr_scan"
    FORM_SUBMIT = "form_submit"
    DUCKY_BEACON = "ducky_beacon"
    USB_DROP = "usb_drop"
    WIFI_CONNECT = "wifi_connect"
    SPAM_COMPLAINT = "spam_complaint"
    UNSUBSCRIBE = "unsubscribe"


class EventLog(Base):
    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    event_type: Mapped[EventType] = mapped_column(Enum(EventType), index=True)
    token: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)

    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id"), nullable=True)

    # 모의 테스트/시뮬레이터 전용 핑 여부 (기본값: False - 실제 훈련 이벤트)
    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    # Client Metadata
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    payload_details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # 서버 로컬 시간(TZ=Asia/Seoul) 기준으로 기록. func.now()(SQLite=UTC) 대신 datetime.now 사용하여
    # 명시 timestamp(datetime.now())와 기본값의 기준(TZ)을 일치시킨다.
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="event_logs")
    campaign: Mapped[Optional["Campaign"]] = relationship("Campaign", back_populates="event_logs")
