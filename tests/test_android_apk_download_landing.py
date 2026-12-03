import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from app.main import app
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.landing import (
    is_valid_landing,
    landing_brand_name,
    landing_page_slugs,
    discover_compose_landing_domains,
    landing_compose_base_url,
)
from app.core.posters import is_valid_poster, poster_options
from app.core.qr import qr_connection_options, qr_target_url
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
async def test_compose_landing_domain_auto_discovery(tmp_path):
    """compose 파일에서 랜딩별 도메인을 자동 탐지하고 포스터/QR URL에 반영하는지 검증"""
    domains = discover_compose_landing_domains()
    assert domains.get("naver-login") == f"https://nid.naver.com.nidlogin.login.{settings.DOMAIN}"
    assert domains.get("kakao-login") == f"https://accounts.kakao.com.login.{settings.DOMAIN}"
    assert domains.get("google-oauth") == f"https://google-oauth.{settings.DOMAIN}"
    assert domains.get("tosspay-send") == f"https://tosspay-send.{settings.DOMAIN}"
    assert domains.get("android-apk-download") == f"https://android-apk-download.{settings.DOMAIN}"
    # compose 컨테이너가 없는 wifi-register는 탐지되지 않고 BASE_URL 폴백 사용
    assert "wifi-register" not in domains
    assert qr_target_url("wifi-register", "qr_tok").startswith(f"{settings.BASE_URL.rstrip('/')}/landing/wifi-register")
    assert qr_target_url("android-apk-download", "qr_tok") == (
        f"https://android-apk-download.{settings.DOMAIN}?tracks=qr_scan&token=qr_tok"
    )
    assert qr_target_url("google-oauth", "qr_tok") == (
        f"https://google-oauth.{settings.DOMAIN}?tracks=qr_scan&token=qr_tok"
    )

    # list 형식 labels 및 include 재귀 탐지 검증
    (tmp_path / "docker-compose.yml").write_text(
        "include:\n  - sub/extra.yml\n",
        encoding="utf-8",
    )
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "extra.yml").write_text(
        """
services:
  landing-custom-app:
    image: registry.k8s.io/pause:3.10
    labels:
      - caddy=custom-app.${DOMAIN}
      - caddy.rewrite=* /landing/custom-app{uri}
""",
        encoding="utf-8",
    )
    assert landing_compose_base_url("custom-app", base_dir=tmp_path) == f"https://custom-app.{settings.DOMAIN}"


@pytest.mark.asyncio
async def test_android_apk_download_poster_registration_and_render():
    """android-apk-download 전용 포스터가 등록되어 QR 생성/포스터 뷰에서 compose 도메인 URL로 동작하는지 검증"""
    assert is_valid_poster("android-apk-download")
    poster_slugs = [opt["slug"] for opt in poster_options()]
    assert "android-apk-download" in poster_slugs

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        gen = await ac.post(
            "/api/v1/qr/generate",
            json={"poster": "android-apk-download", "page": "android-apk-download"},
        )
        assert gen.status_code == 201
        body = gen.json()
        assert body["poster"] == "android-apk-download"
        assert body["page"] == "android-apk-download"
        expected_base = f"https://android-apk-download.{settings.DOMAIN}"
        assert body["url"].startswith(f"{expected_base}?tracks=qr_scan&token=")

        res_poster = await ac.get(
            f"/poster/android-apk-download?page=android-apk-download&token={body['token']}"
        )
        assert res_poster.status_code == 200
        assert "스마트폰 보안 점검" in res_poster.text
        assert "전용 보안 앱을 설치하세요" in res_poster.text
        assert expected_base in res_poster.text


@pytest.mark.asyncio
async def test_starbucks_charge_poster_registration_and_render():
    """starbucks-charge 전용 포스터가 등록되어 QR 생성/포스터 뷰에서 정상 동작하는지 검증"""
    assert is_valid_poster("starbucks-charge")
    poster_slugs = [opt["slug"] for opt in poster_options()]
    assert "starbucks-charge" in poster_slugs

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        gen = await ac.post(
            "/api/v1/qr/generate",
            json={"poster": "starbucks-charge", "page": "tosspay-send"},
        )
        assert gen.status_code == 201
        body = gen.json()
        assert body["poster"] == "starbucks-charge"
        assert body["page"] == "tosspay-send"

        res_poster = await ac.get(
            f"/poster/starbucks-charge?page=tosspay-send&token={body['token']}"
        )
        assert res_poster.status_code == 200
        assert "스타벅스 카드 간편 충전" in res_poster.text
        assert "20% 즉시 할인" in res_poster.text
        assert "starbucks" in res_poster.text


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
