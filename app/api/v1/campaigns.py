from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from datetime import datetime

from app.core.database import get_db
from app.models.campaign import Campaign, CampaignStatus
from app.schemas.campaign import CampaignCreate, CampaignResponse, CampaignStatusUpdate

router = APIRouter(prefix="/campaigns", tags=["Campaigns"])


@router.post("/", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: CampaignCreate,
    db: AsyncSession = Depends(get_db)
):
    """신규 보안 훈련 캠페인 생성"""
    tmpl_code = payload.template_code.value if hasattr(payload.template_code, "value") else payload.template_code
    campaign = Campaign(
        name=payload.name,
        description=payload.description,
        target_department=payload.target_department,
        template_code=tmpl_code,
        status=CampaignStatus.DRAFT
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.get("/", response_model=List[CampaignResponse])
async def list_campaigns(
    db: AsyncSession = Depends(get_db)
):
    """훈련 캠페인 목록 조회"""
    stmt = select(Campaign).order_by(Campaign.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()


@router.patch("/{campaign_id}/status", response_model=CampaignResponse)
async def update_campaign_status(
    campaign_id: int,
    payload: CampaignStatusUpdate,
    db: AsyncSession = Depends(get_db)
):
    """훈련 캠페인 상태 변경"""
    stmt = select(Campaign).where(Campaign.id == campaign_id)
    res = await db.execute(stmt)
    campaign = res.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=404, detail="캠페인을 찾을 수 없습니다.")

    campaign.status = payload.status
    if payload.status == CampaignStatus.RUNNING and not campaign.started_at:
        campaign.started_at = datetime.now()
    elif payload.status == CampaignStatus.COMPLETED:
        campaign.ended_at = datetime.now()

    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.delete("/{campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campaign(
    campaign_id: int,
    db: AsyncSession = Depends(get_db)
):
    """훈련 캠페인 삭제"""
    stmt = select(Campaign).where(Campaign.id == campaign_id)
    res = await db.execute(stmt)
    campaign = res.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=404, detail="캠페인을 찾을 수 없습니다.")

    await db.delete(campaign)
    await db.commit()
    return None
