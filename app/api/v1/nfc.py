from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional

from app.core.database import get_db
from app.core.config import settings
from app.core.security import generate_tracking_token
from app.models.nfc_card import NfcCard
from app.models.equipment import TrainingEquipment, EquipmentType
from app.schemas.nfc_card import NfcCardCreate, NfcCardUpdate, NfcCardResponse
from app.schemas.equipment import EquipmentResponse

router = APIRouter(prefix="/nfc", tags=["NFC Digital Business Cards"])


def _build_response_obj(card: NfcCard, eq_name: Optional[str] = None) -> NfcCardResponse:
    base_url = settings.BASE_URL.rstrip("/")
    tag_url = f"{base_url}/card/{card.device_token}"
    resp = NfcCardResponse.model_validate(card)
    resp.tag_url = tag_url
    resp.equipment_name = eq_name or (card.equipment.equipment_name if card.equipment else None)
    return resp


@router.get("/cards", response_model=List[NfcCardResponse])
async def list_nfc_cards(db: AsyncSession = Depends(get_db)):
    """등록된 모든 NFC 디지털 명함 목록 조회"""
    stmt = select(NfcCard).order_by(NfcCard.created_at.desc())
    res = await db.execute(stmt)
    cards = res.scalars().all()

    result = []
    for c in cards:
        eq_name = None
        if c.equipment_id:
            eq = await db.get(TrainingEquipment, c.equipment_id)
            if eq:
                eq_name = eq.equipment_name
        result.append(_build_response_obj(c, eq_name))
    return result


@router.get("/cards/{card_id}", response_model=NfcCardResponse)
async def get_nfc_card(card_id: int, db: AsyncSession = Depends(get_db)):
    """단일 NFC 디지털 명함 조회"""
    card = await db.get(NfcCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="NFC 명함을 찾을 수 없습니다.")
    eq_name = None
    if card.equipment_id:
        eq = await db.get(TrainingEquipment, card.equipment_id)
        if eq:
            eq_name = eq.equipment_name
    return _build_response_obj(card, eq_name)


@router.get("/cards/by-token/{token}", response_model=NfcCardResponse)
async def get_nfc_card_by_token(token: str, db: AsyncSession = Depends(get_db)):
    """토큰(device_token)으로 NFC 디지털 명함 조회"""
    stmt = select(NfcCard).where(NfcCard.device_token == token)
    res = await db.execute(stmt)
    card = res.scalar_one_or_none()
    if not card:
        # 만약 장비는 있는데 카드가 아직 없으면 자동 기본 카드 생성
        eq_stmt = select(TrainingEquipment).where(TrainingEquipment.device_token == token)
        eq = (await db.execute(eq_stmt)).scalar_one_or_none()
        if eq:
            card = NfcCard(
                card_title=eq.equipment_name,
                equipment_id=eq.id,
                device_token=token,
                name="사내 보안 담당자",
                company="RansomGuard",
                position="보안 운영팀",
                bio="RansomGuard 보안 인식 훈련 NFC 스마트 명함입니다.",
                custom_links=[
                    {"label": "회사 웹사이트", "icon": "fa-solid fa-globe", "url": settings.BASE_URL},
                    {"label": "보안 센터", "icon": "fa-solid fa-shield-halved", "url": f"{settings.BASE_URL}/dashboard"}
                ]
            )
            db.add(card)
            await db.commit()
            await db.refresh(card)
            return _build_response_obj(card, eq.equipment_name)
        raise HTTPException(status_code=404, detail="해당 토큰의 NFC 명함을 찾을 수 없습니다.")
    eq_name = None
    if card.equipment_id:
        eq = await db.get(TrainingEquipment, card.equipment_id)
        if eq:
            eq_name = eq.equipment_name
    return _build_response_obj(card, eq_name)


@router.post("/cards", response_model=NfcCardResponse, status_code=status.HTTP_201_CREATED)
async def create_nfc_card(payload: NfcCardCreate, db: AsyncSession = Depends(get_db)):
    """신규 NFC 디지털 명함 생성 (선택적으로 최상위 훈련 장비 자동 연동)"""
    device_token = payload.device_token
    equipment_id = payload.equipment_id
    eq_name = None

    if equipment_id:
        eq = await db.get(TrainingEquipment, equipment_id)
        if not eq:
            raise HTTPException(status_code=404, detail="연결할 훈련 장비를 찾을 수 없습니다.")
        device_token = eq.device_token
        eq_name = eq.equipment_name
    else:
        # 장비 ID가 전달되지 않은 경우 훈련 장비 자동 생성
        if not device_token:
            device_token = f"eq_nfc_{generate_tracking_token(16)}"
        new_eq = TrainingEquipment(
            equipment_name=f"{payload.name} NFC 명함 ({payload.company})",
            equipment_type=EquipmentType.NFC_CARD,
            device_token=device_token,
            description=f"디지털 명함 연동 훈련 전용 NFC 태그 ({payload.name})"
        )
        db.add(new_eq)
        await db.flush()
        equipment_id = new_eq.id
        eq_name = new_eq.equipment_name

    # 중복 토큰 검사
    existing = (await db.execute(select(NfcCard).where(NfcCard.device_token == device_token))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="이미 해당 장비 토큰으로 등록된 디지털 명함이 존재합니다.")

    card = NfcCard(
        card_title=payload.card_title or f"{payload.name}의 명함",
        equipment_id=equipment_id,
        device_token=device_token,
        name=payload.name,
        english_name=payload.english_name,
        company=payload.company,
        department=payload.department,
        position=payload.position,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
        photo_url=payload.photo_url,
        bio=payload.bio,
        theme_color=payload.theme_color or "#38bdf8",
        custom_links=[item.model_dump() for item in payload.custom_links]
    )
    db.add(card)
    await db.commit()
    await db.refresh(card)
    return _build_response_obj(card, eq_name)


@router.put("/cards/{card_id}", response_model=NfcCardResponse)
async def update_nfc_card(card_id: int, payload: NfcCardUpdate, db: AsyncSession = Depends(get_db)):
    """NFC 디지털 명함 정보 수정"""
    card = await db.get(NfcCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="NFC 명함을 찾을 수 없습니다.")

    data = payload.model_dump(exclude_unset=True)
    if "custom_links" in data and data["custom_links"] is not None:
        data["custom_links"] = [
            link if isinstance(link, dict) else link.model_dump() for link in data["custom_links"]
        ]

    for key, value in data.items():
        setattr(card, key, value)

    # 장비 변경 시 토큰 동기화
    if "equipment_id" in data and data["equipment_id"]:
        eq = await db.get(TrainingEquipment, data["equipment_id"])
        if eq:
            card.device_token = eq.device_token

    await db.commit()
    await db.refresh(card)

    eq_name = None
    if card.equipment_id:
        eq = await db.get(TrainingEquipment, card.equipment_id)
        if eq:
            eq_name = eq.equipment_name
    return _build_response_obj(card, eq_name)


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_nfc_card(card_id: int, db: AsyncSession = Depends(get_db)):
    """NFC 디지털 명함 삭제"""
    card = await db.get(NfcCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="NFC 명함을 찾을 수 없습니다.")
    await db.delete(card)
    await db.commit()
    return None


@router.get("/equipments", response_model=List[EquipmentResponse])
async def list_nfc_equipments(db: AsyncSession = Depends(get_db)):
    """NFC 명함과 연동 가능한 장비 목록 조회 (NFC_CARD 유형 또는 전체 훈련장비)"""
    stmt = select(TrainingEquipment).where(
        (TrainingEquipment.equipment_type == EquipmentType.NFC_CARD) | (TrainingEquipment.equipment_type == EquipmentType.OTHER)
    ).order_by(TrainingEquipment.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()

