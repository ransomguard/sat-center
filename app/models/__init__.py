from app.models.user import Department, User
from app.models.campaign import Campaign, MailTemplate, CampaignStatus
from app.models.event_log import EventLog, EventType
from app.models.device import Device, DeviceType
from app.models.equipment import TrainingEquipment, EquipmentType
from app.models.email_dispatch import EmailDispatch
from app.models.wifi_pro import WifiProLog
from app.models.form_submit_log import FormSubmitLog
from app.models.nfc_card import NfcCard

__all__ = [
    "Department",
    "User",
    "Campaign",
    "MailTemplate",
    "CampaignStatus",
    "EventLog",
    "EventType",
    "Device",
    "DeviceType",
    "TrainingEquipment",
    "EquipmentType",
    "EmailDispatch",
    "WifiProLog",
    "FormSubmitLog",
    "NfcCard",
]
