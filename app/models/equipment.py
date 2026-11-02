from sqlalchemy import String, Integer, DateTime, Enum, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from typing import Optional
import enum
from app.core.database import Base


class EquipmentType(str, enum.Enum):
    RUBBER_DUCKY = "rubber_ducky"
    USB_DROP = "usb_drop"
    WIFI_PINEAPPLE = "wifi_pineapple"
    NFC_CARD = "nfc_card"
    OTHER = "other"


class TrainingEquipment(Base):
    __tablename__ = "training_equipments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    equipment_name: Mapped[str] = mapped_column(String(150))
    equipment_type: Mapped[EquipmentType] = mapped_column(Enum(EquipmentType), default=EquipmentType.RUBBER_DUCKY)
    serial_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    device_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    creator: Mapped[Optional["User"]] = relationship("User")
