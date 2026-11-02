from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List, Dict, Optional

from app.core.database import get_db
from app.models.campaign import Campaign
from app.models.user import User
from app.models.device import Device
from app.models.equipment import TrainingEquipment
from app.models.event_log import EventLog, EventType
from app.schemas.campaign import StatsOverview
from app.schemas.tracking import EventLogResponse

router = APIRouter(prefix="/stats", tags=["API Statistics & Dashboard"])


@router.get("/overview", response_model=StatsOverview)
async def get_stats_overview(
    is_simulation: Optional[bool] = Query(None, description="시뮬레이션 핑만 집계 여부"),
    include_simulation: bool = Query(False, description="시뮬레이션 모의 핑 포함 여부 (True: 실제 + 시뮬레이션 전체 집계)"),
    db: AsyncSession = Depends(get_db)
):
    """센터 전체 훈련, 사용자, 기기, 최상위 장비 및 동적 위험 행위 수치 집계"""
    total_campaigns = (await db.execute(select(func.count(Campaign.id)))).scalar() or 0
    total_users = (await db.execute(select(func.count(User.id)))).scalar() or 0
    total_devices = (await db.execute(select(func.count(Device.id)))).scalar() or 0
    total_equipments = (await db.execute(select(func.count(TrainingEquipment.id)))).scalar() or 0

    # EventLog 필터링 (include_simulation 또는 is_simulation 조건 적용)
    event_query = select(EventLog)
    if include_simulation:
        pass  # 실제 데이터 + 시뮬레이션 데이터 전체 집계
    elif is_simulation is not None:
        event_query = event_query.where(EventLog.is_simulation == is_simulation)
    else:
        event_query = event_query.where(EventLog.is_simulation == False)

    total_events = (await db.execute(select(func.count()).select_from(event_query.subquery()))).scalar() or 0

    # 미등록 사용자/계정 위협 수집 건수 집계 (user_id IS NULL)
    unreg_query = event_query.where(EventLog.user_id.is_(None))
    unregistered_events_count = (await db.execute(select(func.count()).select_from(unreg_query.subquery()))).scalar() or 0

    # 유형별 동적 집계 (group by event_type)
    type_stmt = select(EventLog.event_type, func.count(EventLog.id))
    if include_simulation:
        pass
    elif is_simulation is not None:
        type_stmt = type_stmt.where(EventLog.is_simulation == is_simulation)
    else:
        type_stmt = type_stmt.where(EventLog.is_simulation == False)
    type_stmt = type_stmt.group_by(EventLog.event_type)

    type_res = await db.execute(type_stmt)
    event_type_counts: Dict[str, int] = {str(evt_type.value if hasattr(evt_type, 'value') else evt_type): count for evt_type, count in type_res.all()}

    open_count = event_type_counts.get("email_open", 0)
    click_count = event_type_counts.get("link_click", 0)
    submit_count = event_type_counts.get("form_submit", 0)
    ducky_count = event_type_counts.get("ducky_beacon", 0)
    usb_drop_count = event_type_counts.get("usb_drop", 0)
    wifi_count = event_type_counts.get("wifi_connect", 0)
    nfc_count = event_type_counts.get("nfc_tag", 0)

    return StatsOverview(
        total_campaigns=total_campaigns,
        total_users=total_users,
        total_devices=total_devices,
        total_equipments=total_equipments,
        total_events=total_events,
        email_open_count=open_count,
        link_click_count=click_count,
        form_submit_count=submit_count,
        ducky_beacon_count=ducky_count,
        usb_drop_count=usb_drop_count,
        wifi_connect_count=wifi_count,
        nfc_tag_count=nfc_count,
        unregistered_events_count=unregistered_events_count,
        event_type_counts=event_type_counts
    )


@router.get("/events", response_model=List[EventLogResponse])
async def list_recent_events(
    limit: int = 50,
    is_simulation: Optional[bool] = Query(None, description="시뮬레이션 모의 핑 필터 (False: 실제만, True: 시뮬레이션만)"),
    include_simulation: bool = Query(False, description="시뮬레이션 모의 핑 포함 여부 (True: 실제 + 시뮬레이션 전체 목록)"),
    event_type: Optional[EventType] = Query(None, description="특정 이벤트 타입 필터 (예: wifi_connect)"),
    user_id: Optional[int] = Query(None, description="특정 사용자의 이벤트만 (점수 상세 모달용)"),
    campaign_id: Optional[int] = Query(None, description="특정 캠페인의 이벤트만 (캠페인 상세 모달용)"),
    token: Optional[str] = Query(None, description="특정 토큰(이메일/QR)의 이벤트만 (발송 메일·QR 상세 모달용)"),
    equipment_id: Optional[int] = Query(None, description="특정 훈련 장비의 이벤트만 (device_token/serial_number로 매칭, 장비 상세 모달용)"),
    before_id: Optional[int] = Query(None, description="이 id보다 작은(더 과거) 이벤트만 (무한 스크롤 커서)"),
    db: AsyncSession = Depends(get_db)
):
    """최근 감지된 위험 행위 이벤트 로그 목록 (event_type/user_id/campaign_id/token/equipment_id 필터, before_id 커서 페이지네이션 지원)"""
    stmt = select(EventLog)
    if include_simulation:
        pass  # 실제 + 시뮬레이션 전체 목록
    elif is_simulation is not None:
        stmt = stmt.where(EventLog.is_simulation == is_simulation)
    else:
        stmt = stmt.where(EventLog.is_simulation == False)

    # 상세 모달 및 전용 페이지용 필터 (지정된 경우에만 AND 조건으로 추가)
    if event_type is not None:
        stmt = stmt.where(EventLog.event_type == event_type)
    if user_id is not None:
        stmt = stmt.where(EventLog.user_id == user_id)
    if campaign_id is not None:
        stmt = stmt.where(EventLog.campaign_id == campaign_id)
    if token:
        stmt = stmt.where(EventLog.token == token)
    # 장비 상세: 해당 장비의 device_token 또는 serial_number로 들어온 이벤트
    if equipment_id is not None:
        eq = await db.get(TrainingEquipment, equipment_id)
        eq_tokens = [t for t in ([eq.device_token, eq.serial_number] if eq else []) if t]
        # 일치 토큰이 없으면 빈 결과가 되도록 매칭 불가능한 조건 사용
        stmt = stmt.where(EventLog.token.in_(eq_tokens) if eq_tokens else EventLog.id < 0)
    # 무한 스크롤 커서: before_id보다 과거(작은 id) 이벤트만
    if before_id is not None:
        stmt = stmt.where(EventLog.id < before_id)

    stmt = stmt.order_by(EventLog.timestamp.desc()).limit(limit)

    res = await db.execute(stmt)
    return res.scalars().all()


import json
import asyncio
from fastapi.responses import StreamingResponse
from app.core.events import stats_broadcaster

@router.get("/stream")
async def stream_stats_updates():
    """
    대시보드 실시간 비동기 트래킹 이벤트를 수신하는 Server-Sent Events (SSE) 엔드포인트
    (트래킹/시뮬레이션 이벤트 수집 발생 시 즉시 클라이언트로 브로드캐스트)
    """
    async def event_generator():
        queue = stats_broadcaster.subscribe()
        try:
            yield "event: stats_update\ndata: {\"type\": \"connected\"}\n\n"
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: stats_update\ndata: {json.dumps(data)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            stats_broadcaster.unsubscribe(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
