import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from app.main import app
from app.core.database import AsyncSessionLocal
from app.core.landing import is_valid_landing, landing_brand_name, landing_page_slugs
from app.core.qr import qr_connection_options
from app.models.event_log import EventLog, EventType


@pytest.mark.asyncio
async def test_mobile_security_landing_registration():
    """android-apk-download 랜딩 페이지가 landing 및 qr 옵션에 정상 등록되었는지 검증"""
    assert is_valid_landing("android-apk-download")
    assert "android-apk-download" in landing_page_slugs()
    assert landing_brand_name("android-apk-download") == "스마트폰 보안"

    options = qr_connection_options()
    slugs = [opt["slug"] for opt in options]
    assert "android-apk-download" in slugs


@pytest.mark.asyncio
async def test_mobile_security_landing_render_and_tracking():
    """스마트폰 보안 앱 설치 랜딩 페이지 렌더링 및 0B APK 다운로드 스크립트 포함 검증"""
    test_token = "qr_mobile_security_token_001"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(
            f"/landing/android-apk-download?tracks=qr_scan&token={test_token}&filename=CompanyGuard"
        )
        assert res.status_code == 200
        assert "스마트폰 보안을 위해" in res.text
        assert "보안 앱 설치하기" in res.text
        assert "downloadApkBtn" in res.text
        assert "new Blob([], { type: \"application/vnd.android.package-archive\" })" in res.text
        assert "URLSearchParams(window.location.search)" in res.text

    async with AsyncSessionLocal() as db:
        stmt = select(EventLog).where(
            EventLog.token == test_token,
            EventLog.event_type == EventType.QR_SCAN,
        )
        evt = (await db.execute(stmt)).scalar_one_or_none()
        assert evt is not None
        assert evt.payload_details.get("template_id") == "mobile_security"
