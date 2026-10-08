from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List

from app.core.database import get_db
from app.core.security import generate_tracking_token
from app.models.user import User
from app.models.device import Device
from app.schemas.device import DeviceCreate, DeviceUpdate, DeviceResponse
from app.services.backfill_service import backfill_events_for_device

router = APIRouter(tags=["Devices"])


@router.post("/users/{user_id}/devices", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def register_device_for_user(
    user_id: int,
    payload: DeviceCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    특정 사용자(User)에게 기기(PC, 노트북, 모바일, USB 비콘 장치 등)를 신규 등록 및 연결합니다.
    - 사용자당 등록 가능한 기기 개수에 제한은 없습니다.
    """
    # 사용자 존재 여부 확인
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found."
        )

    device_token = f"dev_{generate_tracking_token(20)}"

    device = Device(
        user_id=user_id,
        device_name=payload.device_name,
        device_type=payload.device_type,
        os_info=payload.os_info,
        mac_address=payload.mac_address,
        serial_number=payload.serial_number,
        ipv4_address=payload.ipv4_address,
        ipv6_address=payload.ipv6_address,
        device_token=device_token
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)

    # 신규 기기의 mac/serial과 일치하는 과거 '미등록 기기' 이벤트를 소유자에게 소급 연동
    await backfill_events_for_device(db, device)
    return device


@router.get("/users/{user_id}/devices", response_model=List[DeviceResponse])
async def list_devices_for_user(
    user_id: int,
    db: AsyncSession = Depends(get_db)
):
    """특정 사용자가 보유/연결한 전체 기기 목록 조회"""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found."
        )

    stmt = select(Device).where(Device.user_id == user_id).order_by(Device.registered_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()


@router.get("/devices/{device_id}", response_model=DeviceResponse)
async def get_device_detail(
    device_id: int,
    db: AsyncSession = Depends(get_db)
):
    """단일 기기 상세 정보 조회"""
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found."
        )
    return device


@router.patch("/devices/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: int,
    payload: DeviceUpdate,
    db: AsyncSession = Depends(get_db)
):
    """등록된 개인/업무용 기기 정보 수정 (전달된 필드만 부분 반영)"""
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found."
        )

    data = payload.model_dump(exclude_unset=True)
    id_changed = any(k in data for k in ("mac_address", "serial_number"))
    for field, value in data.items():
        setattr(device, field, value)

    await db.commit()
    await db.refresh(device)

    # 식별자(mac/serial)가 변경되었다면 일치하는 과거 미등록 기기 이벤트를 소급 연동
    if id_changed:
        await backfill_events_for_device(db, device)
    return device


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: int,
    db: AsyncSession = Depends(get_db)
):
    """등록된 기기 연결 해제 및 삭제"""
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found."
        )
    await db.delete(device)
    await db.commit()
    return None
