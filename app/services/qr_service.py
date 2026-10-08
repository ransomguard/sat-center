"""
QR 토큰 유입 탐지 서비스.

어느 엔드포인트(track/submit·beacon·wifi, 랜딩 등)로든 특정 token이 들어오면,
그 token이 발급된 QR(QrCode)인지 조회하여 "이 QR을 통해 유입되었다"는 메타데이터를 만든다.
"""
from typing import Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.qr_code import QrCode


async def resolve_qr_for_token(db: AsyncSession, token: Optional[str]) -> Optional[QrCode]:
    """token이 발급된 QR 코드이면 해당 QrCode를 반환, 아니면 None."""
    if not token:
        return None
    return (await db.execute(
        select(QrCode).where(QrCode.token == token)
    )).scalar_one_or_none()


def qr_payload_tag(qr: QrCode) -> Dict[str, Any]:
    """이벤트 payload_details에 합칠 'QR 유입' 태그."""
    return {
        "via_qr": True,
        "qr_token": qr.token,
        "qr_source": qr.source,          # landing | upload
        "qr_poster": qr.poster,
        "qr_file": qr.qr_file,           # upload 모드일 때 파일명
        "qr_landing": qr.page,           # landing 모드일 때 연결 랜딩 slug
    }
