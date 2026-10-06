from app.schemas.tracking import (
    TrackingPayload,
    TrackingPayloadBase,
    EmailPixelPayload,
    LinkClickPayload,
    FormSubmitPayload,
    DuckyBeaconPayload,
    EventLogResponse
)
from app.schemas.campaign import CampaignCreate, CampaignResponse, StatsOverview
from app.schemas.user import UserCreate, UserResponse, UserDetailResponse
from app.schemas.device import DeviceCreate, DeviceResponse
from app.schemas.equipment import EquipmentCreate, EquipmentResponse
from app.schemas.email import EmailTemplateID, SendPhishingEmailRequest, SendPhishingEmailResponse

__all__ = [
    "TrackingPayload",
    "TrackingPayloadBase",
    "EmailPixelPayload",
    "LinkClickPayload",
    "FormSubmitPayload",
    "DuckyBeaconPayload",
    "EventLogResponse",
    "UserCreate",
    "UserResponse",
    "UserDetailResponse",
    "CampaignCreate",
    "CampaignResponse",
    "StatsOverview",
    "DeviceCreate",
    "DeviceResponse",
    "EquipmentCreate",
    "EquipmentResponse",
    "EmailTemplateID",
    "SendPhishingEmailRequest",
    "SendPhishingEmailResponse"
]
