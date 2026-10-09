"""
QR 토큰 유입 탐지 서비스.

어느 엔드포인트(track/submit·beacon·wifi, 랜딩 등)로든 특정 token이 들어오면,
그 token이 발급된 QR(QrCode)인지 조회하여 "이 QR을 통해 유입되었다"는 메타데이터를 만든다.
"""
from typing import Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.qr_code import QrCode
from app.models.event_log import EventLog, EventType


async def resolve_qr_for_token(db: AsyncSession, token: Optional[str]) -> Optional[QrCode]:
    """token이 발급된 QR 코드이면 해당 QrCode를 반환, 아니면 None."""
    if not token:
        return None
    return (await db.execute(
        select(QrCode).where(QrCode.token == token)
    )).scalar_one_or_none()


async def attribute_qr_scan_to_user(
    db: AsyncSession,
    token: Optional[str],
    user_id: Optional[int],
    client_ip: Optional[str] = None,
    user_name: Optional[str] = None,
    user_email: Optional[str] = None,
) -> bool:
    """
    QR 랜딩 접속(scan) 시점엔 사용자별 토큰이 아니라 대상 사용자를 특정할 수 없어 QR_SCAN 이벤트가
    user_id=None으로 기록된다. 이후 같은 QR 토큰으로 폼 전송이 들어와 사용자가 식별되면,
    그 사용자가 스캔한 QR_SCAN을 찾아 소급 귀속한다.

    - 매칭 기준: QR_SCAN에는 랜딩 접속 IP가 기록되므로, 폼 전송 IP(client_ip)와 동일한
      미귀속 QR_SCAN을 매칭한다(스캔→폼제출이 보통 같은 단말/IP에서 일어남).
      사내 전용 환경에서는 직원별로 IP가 구분되므로 '본인이 스캔한 로그'를 정확히 특정할 수 있다.
    - client_ip가 없으면 귀속하지 않는다. (IP 없이 '가장 최근 로그'로 추정하면 엉뚱한 직원에게
      귀속·감점될 수 있어, 오귀속보다 미귀속을 택한다.)
    - 조건에 맞는 미귀속 QR_SCAN이 없으면(랜딩 미경유/IP 불일치 등) 아무것도 하지 않는다.
    반환값: 귀속 수행 여부
    """
    if not token or not user_id or not client_ip or client_ip == "0.0.0.0":
        return False
    qr = await resolve_qr_for_token(db, token)
    if not qr:
        return False

    scan = (await db.execute(
        select(EventLog)
        .where(
            EventLog.event_type == EventType.QR_SCAN,
            EventLog.token == token,
            EventLog.user_id.is_(None),
            EventLog.ip_address == client_ip[:45],  # 랜딩 저장 포맷([:45])과 동일 비교
        )
        .order_by(EventLog.timestamp.desc())
        .limit(1)
    )).scalar_one_or_none()
    if not scan:
        return False

    scan.user_id = user_id
    details = dict(scan.payload_details or {})
    details["user_id"] = user_id
    if user_name:
        details["user_name"] = user_name
    if user_email:
        details["user_email"] = user_email
    details["detection_method"] = "qr_scan_attributed_by_form_submit"
    scan.payload_details = details
    await db.commit()
    return True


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
