from sqlalchemy import String, Integer, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime
from typing import Optional
from app.core.database import Base


class QrCode(Base):
    """
    QR 코드 발급 로그 (토큰 1건 = 발급 1건). 어느 엔드포인트로든 이 token이 들어오면
    '이 QR을 통해 유입'으로 탐지하는 기준점이 된다.

    - source="landing": 랜딩 URL로 직접 생성한 QR (page/url 보유, QR이 해당 URL+token을 인코딩)
    - source="upload" : 관리자가 올린 QR 이미지를 그대로 사용 (qr_file 보유, 이미지 내용은 불변이나
                         내부 전용 token을 발급해 유입 탐지에 활용)
    """
    __tablename__ = "qr_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(20), default="landing", index=True)
    page: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)   # 랜딩 slug (landing 모드)
    label: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)  # 랜딩 표시명
    url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)    # 인코딩된 접속 URL
    qr_file: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # 업로드 QR 파일명 (upload 모드)
    poster: Mapped[str] = mapped_column(String(100))        # 홍보 포스터 slug
    poster_label: Mapped[str] = mapped_column(String(150))  # 포스터 표시명
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), index=True)
