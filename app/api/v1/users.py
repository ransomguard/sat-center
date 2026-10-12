from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from typing import List, Optional

from app.core.database import get_db
from app.models.user import User, Department
from app.schemas.user import UserCreate, UserUpdate, UserResponse, UserDetailResponse, PasswordSet
from app.services.backfill_service import backfill_events_for_user
from app.core.security import generate_temp_password, hash_password

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("/seed", status_code=status.HTTP_201_CREATED)
async def seed_initial_users(db: AsyncSession = Depends(get_db)):
    """
    대시보드 수동 실행용 시드 데이터(임직원 10명, 개인기기, 최상위 훈련 장비, 수집 이벤트) 생성 API
    """
    from app.core.seed import seed_initial_data
    await seed_initial_data(db)
    return {"status": "success", "message": "초기 훈련 데이터 10명이 성공적으로 시드 생성되었습니다."}


@router.post("/", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    db: AsyncSession = Depends(get_db)
):
    """사용자 신규 등록 — 임시 비밀번호를 발급하고 최초 로그인 시 변경을 강제한다."""
    # 부서 처리
    dept_id = None
    if payload.department_name:
        stmt = select(Department).where(Department.name == payload.department_name)
        res = await db.execute(stmt)
        dept = res.scalar_one_or_none()
        if not dept:
            dept = Department(name=payload.department_name)
            db.add(dept)
            await db.flush()
        dept_id = dept.id

    # 임시 비밀번호 발급(평문은 응답으로 1회 반환, 저장은 해시만) + 최초 로그인 변경 강제
    temp_password = generate_temp_password()

    user = User(
        email=payload.email,
        name=payload.name,
        position=payload.position,
        department_id=dept_id,
        is_admin=payload.is_admin,
        password_hash=hash_password(temp_password),
        temp_password=temp_password,  # 값 존재 = 임시 비밀번호 상태(변경 전까지 대시보드 열람 가능)
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    # 신규 사용자 이메일과 일치하는 과거 '미등록' 이벤트를 소급 연동하고 점수 반영
    await backfill_events_for_user(db, user)
    await db.refresh(user)
    return user


@router.post("/{user_id}/reset-password")
async def reset_user_password(user_id: int, db: AsyncSession = Depends(get_db)):
    """사용자 비밀번호 초기화 — 새 임시 비밀번호 발급(해시 저장) + 최초 로그인 변경 강제. 평문은 1회만 반환."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User with ID {user_id} not found.")
    temp_password = generate_temp_password()
    user.password_hash = hash_password(temp_password)
    user.temp_password = temp_password  # 값 존재 = 임시 비밀번호 상태(변경 전까지 대시보드 열람 가능)
    await db.commit()
    return {
        "user_id": user.id,
        "email": user.email,
        "name": user.name,
        "temp_password": temp_password,
    }


@router.post("/{user_id}/set-password", response_model=UserResponse)
async def set_user_password(user_id: int, payload: PasswordSet, db: AsyncSession = Depends(get_db)):
    """관리자가 사용자 비밀번호를 직접 설정 — 해시로 저장하고 temp_password를 해제(None)한다.
    이 경우 임시 비밀번호 상태가 아니므로 최초 로그인 시 변경을 강제하지 않는다."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User with ID {user_id} not found.")
    user.password_hash = hash_password(payload.password)
    user.temp_password = None  # 값 없음 = 영구 비밀번호(최초 로그인 변경 불필요)
    await db.commit()
    await db.refresh(user)
    return user


@router.get("/", response_model=List[UserResponse])
async def list_users(
    skip: int = 0,
    limit: int = 100,
    db: AsyncSession = Depends(get_db)
):
    """등록된 사용자 목록 조회"""
    stmt = select(User).offset(skip).limit(limit)
    res = await db.execute(stmt)
    return res.scalars().all()


@router.get("/{user_id}", response_model=UserDetailResponse)
async def get_user_detail(
    user_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    특정 사용자 상세 정보를 조회합니다.
    - 해당 사용자에게 연결된 기기(devices) 목록이 함께 반환됩니다.
    """
    stmt = select(User).options(selectinload(User.devices)).where(User.id == user_id)
    res = await db.execute(stmt)
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found."
        )
    return user


async def _resolve_department_id(db: AsyncSession, department_name: Optional[str]) -> Optional[int]:
    """부서명을 받아 기존 부서를 조회하거나 신규 생성 후 department_id를 반환. 빈 값이면 None."""
    if not department_name:
        return None
    dept = (await db.execute(
        select(Department).where(Department.name == department_name)
    )).scalar_one_or_none()
    if not dept:
        dept = Department(name=department_name)
        db.add(dept)
        await db.flush()
    return dept.id


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    payload: UserUpdate,
    db: AsyncSession = Depends(get_db)
):
    """사용자 정보 수정 (전달된 필드만 부분 반영)"""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found."
        )

    data = payload.model_dump(exclude_unset=True)
    if "department_name" in data:
        dept_name = data.pop("department_name")
        user.department_id = await _resolve_department_id(db, dept_name)
    email_changed = "email" in data
    for field, value in data.items():
        setattr(user, field, value)

    await db.commit()
    await db.refresh(user)

    # 이메일이 변경되었다면 새 이메일과 일치하는 과거 미등록 이벤트를 소급 연동
    if email_changed:
        await backfill_events_for_user(db, user)
        await db.refresh(user)
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db)
):
    """사용자 삭제 (연결된 기기도 함께 삭제)"""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found."
        )
    await db.delete(user)
    await db.commit()
    return None
