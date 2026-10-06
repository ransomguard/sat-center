from sqlalchemy import String, Integer, DateTime, Enum, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional
import enum
from app.core.database import Base


class DeviceType(str, enum.Enum):
    PC = "pc"
    LAPTOP = "laptop"
    MOBILE = "mobile"
    TABLET = "tablet"
    OTHER = "other"


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)

    device_name: Mapped[str] = mapped_column(String(150))
    device_type: Mapped[DeviceType] = mapped_column(Enum(DeviceType), default=DeviceType.PC)
    os_info: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    mac_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    serial_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ipv4_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    ipv6_address: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    device_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    registered_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    user: Mapped["User"] = relationship("User", back_populates="devices")
