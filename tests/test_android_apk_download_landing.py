import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from app.main import app
from app.core.database import AsyncSessionLocal
from app.core.landing import is_valid_landing, landing_brand_name, landing_page_slugs
from app.core.posters import is_valid_poster, poster_options
from app.core.qr import qr_connection_options
from app.models.event_log import EventLog, EventType


@pytest.mark.asyncio
async def test_android_apk_download_landing_registration():
    """android-apk-download 랜딩 페이지가 landing 및 qr 옵션에 정상 등록되었는지 검증"""
    assert is_valid_landing("android-apk-download")
    assert "android-apk-download" in landing_page_slugs()
    assert landing_brand_name("android-apk-download") == "스마트폰 보안"

    options = qr_connection_options()
    slugs = [opt["slug"] for opt in options]
    assert "android-apk-download" in slugs


@pytest.mark.asyncio
async def test_android_apk_download_poster_registration_and_render():
    """android-apk-download 전용 포스터가 등록되어 QR 생성/포스터 뷰에서 동작하는지 검증"""
    assert is_valid_poster("android-apk-download")
    poster_slugs = [opt["slug"] for opt in poster_options()]
    assert "android-apk-download" in poster_slugs

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res_poster = await ac.get("/poster/android-apk-download")
        assert res_poster.status_code == 200
        assert "스마트폰 보안 점검" in res_poster.text
        assert "전용 보안 앱을 설치하세요" in res_poster.text

        gen = await ac.post(
            "/api/v1/qr/generate",
            json={"poster": "android-apk-download", "page": "android-apk-download"},
        )
        assert gen.status_code == 201
        body = gen.json()
        assert body["poster"] == "android-apk-download"
        assert body["page"] == "android-apk-download"
        assert "/landing/android-apk-download" in body["url"]


@pytest.mark.asyncio
async def test_android_apk_download_landing_render_and_tracking():
    """스마트폰 보안 앱 설치 랜딩 페이지 렌더링 및 0B APK 다운로드 스크립트 포함 검증"""
    test_token = "qr_android_apk_token_001"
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
        assert evt.payload_details.get("template_id") == "android_apk_download"
