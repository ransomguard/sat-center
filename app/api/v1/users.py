from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from typing import List

from app.core.database import get_db
from app.models.user import User, Department
from app.schemas.user import UserCreate, UserResponse, UserDetailResponse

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
    """사용자 신규 등록"""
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

    user = User(
        email=payload.email,
        name=payload.name,
        position=payload.position,
        department_id=dept_id
    )
    db.add(user)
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
