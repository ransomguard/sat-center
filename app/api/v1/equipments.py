from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List

from app.core.database import get_db
from app.core.security import generate_tracking_token
from app.models.equipment import TrainingEquipment
from app.models.user import User
from app.schemas.equipment import EquipmentCreate, EquipmentUpdate, EquipmentResponse
from app.services.backfill_service import backfill_events_for_equipment

router = APIRouter(prefix="/equipments", tags=["Training Equipments"])


@router.post("/", response_model=EquipmentResponse, status_code=status.HTTP_201_CREATED)
async def register_training_equipment(
    payload: EquipmentCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    최상위 훈련 전용 장비(러버더키, 훈련용 USB 디바이스 등)를 등록합니다.
    - 특정 사용자에게 종속되지 않고 센터 전체에서 최상위 공유 관리됩니다.
    - 단, 장비를 추가한 사용자(created_by_user_id)를 함께 기록할 수 있습니다.
    """
    if payload.created_by_user_id:
        creator = await db.get(User, payload.created_by_user_id)
        if not creator:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Creator User with ID {payload.created_by_user_id} not found."
            )

    device_token = f"eq_{generate_tracking_token(20)}"

    equipment = TrainingEquipment(
        equipment_name=payload.equipment_name,
        equipment_type=payload.equipment_type,
        serial_number=payload.serial_number,
        description=payload.description,
        created_by_user_id=payload.created_by_user_id,
        device_token=device_token
    )
    db.add(equipment)
    await db.commit()
    await db.refresh(equipment)

    # 신규 장비의 토큰/시리얼과 일치하는 과거 이벤트의 장비명을 소급 반영
    await backfill_events_for_equipment(db, equipment)
    return equipment


@router.get("/", response_model=List[EquipmentResponse])
async def list_training_equipments(
    skip: int = 0,
    limit: int = 100,
    db: AsyncSession = Depends(get_db)
):
    """등록된 최상위 훈련 장비 전체 목록 조회"""
    stmt = select(TrainingEquipment).order_by(TrainingEquipment.created_at.desc()).offset(skip).limit(limit)
    res = await db.execute(stmt)
    return res.scalars().all()


@router.get("/{equipment_id}", response_model=EquipmentResponse)
async def get_equipment_detail(
    equipment_id: int,
    db: AsyncSession = Depends(get_db)
):
    """단일 훈련 장비 상세 조회"""
    equipment = await db.get(TrainingEquipment, equipment_id)
    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Equipment with ID {equipment_id} not found."
        )
    return equipment


@router.patch("/{equipment_id}", response_model=EquipmentResponse)
async def update_equipment(
    equipment_id: int,
    payload: EquipmentUpdate,
    db: AsyncSession = Depends(get_db)
):
    """등록된 최상위 훈련 전용 장비 정보 수정 (전달된 필드만 부분 반영)"""
    equipment = await db.get(TrainingEquipment, equipment_id)
    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Equipment with ID {equipment_id} not found."
        )

    data = payload.model_dump(exclude_unset=True)
    if data.get("created_by_user_id"):
        creator = await db.get(User, data["created_by_user_id"])
        if not creator:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Creator User with ID {data['created_by_user_id']} not found."
            )
    serial_changed = "serial_number" in data
    for field, value in data.items():
        setattr(equipment, field, value)

    await db.commit()
    await db.refresh(equipment)

    # 시리얼 번호가 변경되었다면 일치하는 과거 이벤트의 장비명을 소급 반영
    if serial_changed:
        await backfill_events_for_equipment(db, equipment)
    return equipment


@router.delete("/{equipment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_equipment(
    equipment_id: int,
    db: AsyncSession = Depends(get_db)
):
    """등록된 훈련 장비 삭제"""
    equipment = await db.get(TrainingEquipment, equipment_id)
    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Equipment with ID {equipment_id} not found."
        )
    await db.delete(equipment)
    await db.commit()
    return None
