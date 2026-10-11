from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field, computed_field
from typing import List, Dict, Optional
from datetime import datetime
from pathlib import Path
import re

from app.core.database import get_db
from app.core.config import settings
from app.core.security import generate_tracking_token
from app.core.landing import is_valid_landing, landing_page_label
from app.core.qr import QR_RESULT_VIEW_PAGE, qr_target_url, qr_connection_options
from app.core.posters import POSTERS, poster_options
from app.models.qr_code import QrCode

router = APIRouter(prefix="/qr", tags=["QR"])

# 관리자가 직접 올린 QR 이미지로 인정할 확장자
_QR_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
_MAX_QR_UPLOAD_BYTES = 5 * 1024 * 1024  # 5MB


def _safe_qr_filename(original: str) -> str:
    """업로드 파일명을 안전하게 정리(경로/특수문자 제거, 확장자 검증)."""
    name = Path(original or "").name  # 경로 요소 제거
    stem, ext = Path(name).stem, Path(name).suffix.lower()
    if ext not in _QR_IMAGE_EXTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="이미지 파일(png/jpg/jpeg/gif/svg/webp)만 업로드할 수 있습니다.")
    stem = re.sub(r"[^A-Za-z0-9가-힣._-]", "_", stem).strip("._") or "qr"
    return f"{stem}{ext}"


class QrGenerateRequest(BaseModel):
    poster: str = Field(..., description="홍보 포스터 slug (예: wifi-event)")
    page: str = Field(..., description="QR이 연결될 랜딩 페이지 slug (예: naver-login)")


class QrSavedApplyRequest(BaseModel):
    poster: str = Field(..., description="홍보 포스터 slug")
    file: str = Field(..., description="서버에 올린 QR 이미지 파일명 (data/qrcodes 내)")


class QrCodeResponse(BaseModel):
    id: int
    source: str = Field("landing", description="landing(랜딩 생성) | upload(관리자 업로드)")
    page: Optional[str] = None
    label: Optional[str] = None
    poster: str
    poster_label: str
    qr_file: Optional[str] = None
    token: str = Field(..., description="QR 전용 트래킹 토큰 (qr_...) - 어느 엔드포인트로 들어와도 이 QR 유입으로 탐지")
    url: Optional[str] = Field(None, description="QR에 인코딩된 접속 URL (landing 모드)")
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def poster_url(self) -> str:
        """포스터(QR 포함)를 보는 페이지 URL"""
        base_url = settings.BASE_URL.rstrip("/")
        if self.source == "upload" and self.qr_file:
            return f"{base_url}/poster/{self.poster}?qr={self.qr_file}"
        return f"{base_url}/poster/{self.poster}?page={self.page}&token={self.token}"


@router.get("/pages", response_model=List[Dict[str, str]])
async def list_landing_pages():
    """QR이 연결될 수 있는 연결 대상 목록 (랜딩 페이지 + 결과 안내 페이지)"""
    return qr_connection_options()


@router.get("/posters", response_model=List[Dict[str, str]])
async def list_posters():
    """QR을 담을 수 있는 홍보 포스터 목록 (landing과 분리된 별도 체계)"""
    return poster_options()


@router.get("/saved", response_model=List[str])
async def list_saved_qr_codes():
    """
    서버(QR_STORAGE_DIR)에 관리자가 직접 올린 QR 이미지 파일명을 동적으로 탐지해 반환합니다.
    - 파일명 자체가 ID이며, 포스터/랜딩에 종속되지 않는 독립 QR입니다.
    """
    storage = Path(settings.QR_STORAGE_DIR)
    if not storage.is_dir():
        return []
    names = [
        p.name for p in storage.iterdir()
        if p.is_file() and p.suffix.lower() in _QR_IMAGE_EXTS
    ]
    return sorted(names)


@router.get("/", response_model=List[QrCodeResponse])
async def list_qr_codes(
    limit: int = 30,
    before_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
):
    """과거에 생성된 QR 코드 발급 로그 (최신순, before_id 커서 페이지네이션 지원)"""
    stmt = select(QrCode).order_by(QrCode.id.desc())
    if before_id is not None:
        stmt = stmt.where(QrCode.id < before_id)
    stmt = stmt.limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return rows


@router.post("/generate", response_model=QrCodeResponse, status_code=status.HTTP_201_CREATED)
async def generate_qr(payload: QrGenerateRequest, db: AsyncSession = Depends(get_db)):
    """
    포스터 + 연결 랜딩 페이지를 선택해 QR 전용 토큰을 발급하고, 접속 URL/발급 로그를 저장합니다.
    - QR에는 랜딩 접속 URL(`...?tracks=qr_scan&download_notice_file=true&token=...`)이 인코딩됩니다.
    - 포스터는 발급된 QR 이미지를 담아 게시하는 홍보물이며, landing과 분리 관리됩니다.
    """
    if payload.poster not in POSTERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="존재하지 않는 포스터입니다.")
    if payload.page != QR_RESULT_VIEW_PAGE and not is_valid_landing(payload.page):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="존재하지 않는 연결 페이지입니다.")

    token = f"qr_{generate_tracking_token(16)}"
    # result-view 선택 시에만 download_notice_file=true가 붙는다 (헬퍼가 분기 처리)
    url = qr_target_url(payload.page, token)
    label = "결과 안내 페이지" if payload.page == QR_RESULT_VIEW_PAGE else landing_page_label(payload.page)

    record = QrCode(
        token=token,
        source="landing",
        page=payload.page,
        label=label,
        url=url,
        poster=payload.poster,
        poster_label=POSTERS[payload.poster],
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


@router.post("/saved/apply", response_model=QrCodeResponse, status_code=status.HTTP_201_CREATED)
async def apply_saved_qr(payload: QrSavedApplyRequest, db: AsyncSession = Depends(get_db)):
    """
    관리자가 올린 QR 이미지를 포스터에 그대로 사용하되, 내부 전용 트래킹 토큰을 발급·저장합니다.
    - 이미지 내용(인코딩)은 변경하지 않습니다.
    - 발급된 token이 어느 엔드포인트로 들어오더라도 '이 QR을 통한 유입'으로 탐지됩니다.
    """
    if payload.poster not in POSTERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="존재하지 않는 포스터입니다.")

    storage = Path(settings.QR_STORAGE_DIR)
    target = (storage.resolve() / payload.file).resolve()
    if storage.resolve() not in target.parents or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="존재하지 않는 QR 이미지 파일입니다.")

    token = f"qr_{generate_tracking_token(16)}"
    record = QrCode(
        token=token,
        source="upload",
        qr_file=payload.file,
        poster=payload.poster,
        poster_label=POSTERS[payload.poster],
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


@router.post("/upload", response_model=QrCodeResponse, status_code=status.HTTP_201_CREATED)
async def upload_qr(
    poster: str = Form(..., description="홍보 포스터 slug"),
    file: UploadFile = File(..., description="업로드할 QR 이미지 파일"),
    db: AsyncSession = Depends(get_db),
):
    """
    웹에서 QR 이미지를 직접 업로드하여 data/qrcodes 폴더에 저장하고, 전용 트래킹 토큰을 발급합니다.
    (저장된 QR 선택과 동일하게 동작하되, 파일을 서버에 자동 저장하는 단계가 추가됨)
    """
    if poster not in POSTERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="존재하지 않는 포스터입니다.")

    safe_name = _safe_qr_filename(file.filename)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="빈 파일입니다.")
    if len(data) > _MAX_QR_UPLOAD_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="파일 크기가 너무 큽니다. (최대 5MB)")

    storage = Path(settings.QR_STORAGE_DIR)
    storage.mkdir(parents=True, exist_ok=True)

    # 파일명 충돌 시 짧은 접미어로 회피
    dest = storage / safe_name
    if dest.exists():
        stem, ext = Path(safe_name).stem, Path(safe_name).suffix
        safe_name = f"{stem}_{generate_tracking_token(4)}{ext}"
        dest = storage / safe_name
    dest.write_bytes(data)

    token = f"qr_{generate_tracking_token(16)}"
    record = QrCode(
        token=token,
        source="upload",
        qr_file=safe_name,
        poster=poster,
        poster_label=POSTERS[poster],
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record
