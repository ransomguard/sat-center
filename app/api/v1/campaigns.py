from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from datetime import datetime
from types import SimpleNamespace

from app.core.database import get_db
from app.models.campaign import Campaign, CampaignStatus
from app.models.user import User, Department
from app.schemas.campaign import (
    CampaignCreate,
    CampaignUpdate,
    CampaignResponse,
    CampaignStatusUpdate,
    CampaignMetrics,
    CampaignLaunchResult,
)
from app.services.campaign_service import launch_campaign, compute_campaign_metrics
from app.core.mailer import is_smtp_configured
from app.core.events import stats_broadcaster


async def _build_target_summary(payload: CampaignCreate, db: AsyncSession) -> str:
    """대상 지정 방식을 사람이 읽을 수 있는 요약 문자열로 변환"""
    if payload.target_type == "departments" and payload.target_refs:
        return ", ".join(str(r) for r in payload.target_refs)
    if payload.target_type == "users" and payload.target_refs:
        try:
            ids = [int(r) for r in payload.target_refs]
        except (ValueError, TypeError):
            ids = []
        names = (await db.execute(select(User.name).where(User.id.in_(ids)))).scalars().all()
        return f"{len(names)}명 지정 ({', '.join(names)})" if names else "직원 지정 없음"
    return "전체"

router = APIRouter(prefix="/campaigns", tags=["Campaigns"])


async def _get_campaign_or_404(campaign_id: int, db: AsyncSession) -> Campaign:
    campaign = (await db.execute(
        select(Campaign).where(Campaign.id == campaign_id)
    )).scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=404, detail="캠페인을 찾을 수 없습니다.")
    return campaign


@router.post("/", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED)
async def create_campaign(payload: CampaignCreate, db: AsyncSession = Depends(get_db)):
    """신규 보안 훈련 캠페인 생성 - 훈련용 이메일 템플릿 + 대상 부서를 묶는 컨테이너"""
    target_type = payload.target_type.value if hasattr(payload.target_type, "value") else payload.target_type
    target_refs = payload.target_refs if target_type != "all" else []
    redirect_url = (payload.redirect_url or "").strip() or None
    error_msg = (payload.error_msg or "").strip() or None
    campaign = Campaign(
        name=payload.name,
        description=payload.description,
        target_type=target_type,
        target_refs=target_refs,
        target_department=await _build_target_summary(payload, db),
        template_code=payload.template_code,
        redirect_url=redirect_url,
        error_msg=error_msg,
        status=CampaignStatus.DRAFT,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.get("/", response_model=List[CampaignResponse])
async def list_campaigns(db: AsyncSession = Depends(get_db)):
    """훈련 캠페인 목록 조회 (캠페인별 타깃/열람/클릭 지표 포함)"""
    campaigns = (await db.execute(
        select(Campaign).order_by(Campaign.created_at.desc())
    )).scalars().all()

    result = []
    for c in campaigns:
        resp = CampaignResponse.model_validate(c)
        resp.metrics = await compute_campaign_metrics(db, c.id)
        result.append(resp)
    return result


@router.get("/{campaign_id}/stats", response_model=CampaignMetrics)
async def get_campaign_stats(campaign_id: int, db: AsyncSession = Depends(get_db)):
    """단일 캠페인의 상세 집계 지표 조회 (열람률/클릭률/제출률 등)"""
    await _get_campaign_or_404(campaign_id, db)
    return await compute_campaign_metrics(db, campaign_id)


@router.post("/{campaign_id}/launch", response_model=CampaignLaunchResult)
async def launch_campaign_endpoint(campaign_id: int, db: AsyncSession = Depends(get_db)):
    """캠페인 실행(Launch) - 대상 부서(또는 전체) 임직원에게 훈련용 이메일 일괄 발송"""
    campaign = await _get_campaign_or_404(campaign_id, db)
    if campaign.status == CampaignStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="이미 종료된 캠페인은 실행할 수 없습니다.")

    # SMTP 설정 미완료 시 실제 발송이 불가하므로 실행을 중단
    if not is_smtp_configured():
        raise HTTPException(
            status_code=400,
            detail="SMTP 메일 서버 설정(SMTP_HOST, SMTP_USER, SMTP_PASS)이 완료되지 않아 캠페인을 실행할 수 없습니다. .env에 유효한 SMTP 설정을 입력한 뒤 다시 시도하세요."
        )

    summary = await launch_campaign(db, campaign)
    await stats_broadcaster.broadcast({"type": "campaign_launched", "campaign_id": campaign.id})

    message = f"캠페인 '{campaign.name}' 실행: 대상 {summary['target_count']}명 중 {summary['sent_count']}건 발송"
    if summary["failed_count"] and summary.get("last_error"):
        message += f" (실패 {summary['failed_count']}건 — 사유: {summary['last_error']})"

    return CampaignLaunchResult(
        campaign_id=campaign.id,
        status=campaign.status,
        target_count=summary["target_count"],
        sent_count=summary["sent_count"],
        failed_count=summary["failed_count"],
        message=message,
    )


@router.patch("/{campaign_id}", response_model=CampaignResponse)
async def update_campaign(
    campaign_id: int,
    payload: CampaignUpdate,
    db: AsyncSession = Depends(get_db),
):
    """캠페인 정보 수정 - 명칭/설명/대상/템플릿을 부분 업데이트하고 대상 요약을 재계산"""
    campaign = await _get_campaign_or_404(campaign_id, db)

    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        campaign.name = data["name"]
    if "description" in data:
        campaign.description = data["description"]
    if "template_code" in data:
        campaign.template_code = data["template_code"]
    if "redirect_url" in data:
        campaign.redirect_url = (data["redirect_url"] or "").strip() or None
    if "error_msg" in data:
        campaign.error_msg = (data["error_msg"] or "").strip() or None
    if "target_type" in data and data["target_type"] is not None:
        tt = data["target_type"]
        campaign.target_type = tt.value if hasattr(tt, "value") else tt
    if "target_refs" in data and data["target_refs"] is not None:
        campaign.target_refs = data["target_refs"]

    # 대상 지정이 all이면 참조값 비우고, 변경 가능성이 있으므로 대상 요약 문자열을 재계산
    if campaign.target_type == "all":
        campaign.target_refs = []
    campaign.target_department = await _build_target_summary(
        SimpleNamespace(target_type=campaign.target_type, target_refs=campaign.target_refs or []),
        db,
    )

    await db.commit()
    await db.refresh(campaign)
    resp = CampaignResponse.model_validate(campaign)
    resp.metrics = await compute_campaign_metrics(db, campaign.id)
    return resp


@router.patch("/{campaign_id}/status", response_model=CampaignResponse)
async def update_campaign_status(
    campaign_id: int,
    payload: CampaignStatusUpdate,
    db: AsyncSession = Depends(get_db),
):
    """훈련 캠페인 상태 변경 (종료 시 ended_at 기록 -> 이후 지각 이벤트는 통계/점수 제외)"""
    campaign = await _get_campaign_or_404(campaign_id, db)

    campaign.status = payload.status
    if payload.status == CampaignStatus.RUNNING and not campaign.started_at:
        campaign.started_at = datetime.now()
    elif payload.status == CampaignStatus.COMPLETED and not campaign.ended_at:
        campaign.ended_at = datetime.now()

    await db.commit()
    await db.refresh(campaign)
    resp = CampaignResponse.model_validate(campaign)
    resp.metrics = await compute_campaign_metrics(db, campaign.id)
    return resp


@router.delete("/{campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campaign(campaign_id: int, db: AsyncSession = Depends(get_db)):
    """훈련 캠페인 삭제"""
    campaign = await _get_campaign_or_404(campaign_id, db)
    await db.delete(campaign)
    await db.commit()
    return None
