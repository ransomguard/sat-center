from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional
from app.core.database import Base


class WifiProLog(Base):
    """
    Wi-Fi AP Pro 에이전트(/api/v1/track/wifi-pro)로부터 수신된 단말 상세 패킷/DNS/세션 갱신 로그.
    - 대시보드 메인 이벤트 피드(EventLog) 및 KPI 집계와는 완벽히 분리 저장된다.
    - wifi_connect 이벤트를 클릭했을 때 해당 접속 단말/AP의 상세 트래픽 목록으로 조회된다.
    """
    __tablename__ = "wifi_pro_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    token: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)

    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    user_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    user_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    detection_method: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    bssid: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    mac_or_serial: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    ssid: Mapped[Optional[str]] = mapped_column(String(128), index=True, nullable=True)
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    hostname: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    dns_queries: Mapped[Optional[list]] = mapped_column(JSON, default=list)
    packets: Mapped[int] = mapped_column(Integer, default=0)
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    connected_seconds: Mapped[float] = mapped_column(Float, default=0.0)

    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    client_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)

    user: Mapped[Optional["User"]] = relationship("User")
