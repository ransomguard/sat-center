from pydantic import BaseModel, ConfigDict
from typing import Optional, Dict
from datetime import datetime
from app.models.campaign import CampaignStatus


class CampaignCreate(BaseModel):
    name: str
    description: Optional[str] = None
    template_id: Optional[int] = None


class CampaignResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    status: CampaignStatus
    template_id: Optional[int]
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class StatsOverview(BaseModel):
    total_campaigns: int
    total_users: int
    total_devices: int
    total_equipments: int
    total_events: int
    email_open_count: int
    link_click_count: int
    form_submit_count: int
    ducky_beacon_count: int
    event_type_counts: Dict[str, int] = {} # 모든 위협 수집 유형별 동적 집계 맵
