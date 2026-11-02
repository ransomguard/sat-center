import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from app.main import app
from app.core.database import AsyncSessionLocal
from app.core.landing import is_valid_landing, landing_brand_name, landing_page_slugs
from app.core.qr import qr_target_url, qr_connection_options
from app.models.event_log import EventLog, EventType
from app.models.form_submit_log import FormSubmitLog


@pytest.mark.asyncio
async def test_wifi_register_landing_registration():
    """wifi-register 랜딩 페이지가 landing 및 qr 옵션에 정상 등록되었는지 검증"""
    assert is_valid_landing("wifi-register")
    assert "wifi-register" in landing_page_slugs()
    assert landing_brand_name("wifi-register") == "무료 Wi-Fi"

    options = qr_connection_options()
    slugs = [opt["slug"] for opt in options]
    assert "wifi-register" in slugs


@pytest.mark.asyncio
async def test_qr_target_url_contains_tracks():
    """qr_target_url 생성 시 tracks=qr_scan 쿼리 스트링이 확실하게 포함되는지 검증"""
    url = qr_target_url("wifi-register", "qr_sample_token_123")
    assert "tracks=qr_scan" in url
    assert "token=qr_sample_token_123" in url
    assert "/landing/wifi-register" in url


@pytest.mark.asyncio
async def test_wifi_register_landing_page_render_and_tracking():
    """스마트폰 QR 스캔 시 wifi-register 랜딩 페이지 접속 및 qr_scan 이벤트 수집 검증"""
    test_token = "qr_wifi_test_token_888"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 랜딩 페이지 GET 요청
        res = await ac.get(f"/landing/wifi-register?tracks=qr_scan&token={test_token}")
        assert res.status_code == 200
        assert "고속 무료 Wi-Fi" in res.text
        assert "와이파이를 이용하시려면 로그인이 필요합니다" in res.text
        assert "Enterprise Guest Wi-Fi" in res.text
        assert "안전한 네트워크" in res.text
        assert "소속 부서" not in res.text
        assert "handleLandingFormSubmit" in res.text

    # DB에 EventLog(QR_SCAN)가 기록되었는지 확인
    async with AsyncSessionLocal() as db:
        stmt = select(EventLog).where(
            EventLog.token == test_token,
            EventLog.event_type == EventType.QR_SCAN
        )
        evt = (await db.execute(stmt)).scalar_one_or_none()
        assert evt is not None


@pytest.mark.asyncio
async def test_wifi_register_form_submit_and_log_modal_data():
    """회원가입 폼 전송 시 FormSubmitLog에 마스킹된 패스워드와 추가 필드가 저장되는지 검증"""
    test_token = "qr_wifi_submit_token_999"

    # 1. 랜딩 접속 (qr_scan 기록)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.get(f"/landing/wifi-register?tracks=qr_scan&token={test_token}")

        # 2. 폼 전송 (track/submit)
        submit_payload = {
            "token": test_token,
            "is_simulation": False,
            "submitted_email_or_id": "test_emp@company.local",
            "submitted_password": "SuperSecretPassword123!",
            "form_fields": {
                "user_name": "홍길동",
                "phone": "010-9876-5432",
                "agree_terms": "on"
            }
        }
        res_submit = await ac.post("/api/v1/track/submit", json=submit_payload)
        assert res_submit.status_code == 200
        data = res_submit.json()
        assert data["recorded"] is True

        # 3. result-view 접속 (tracks=qr_scan,form_submit 멱등 기록 및 결과 페이지 렌더링)
        res_rv = await ac.get(f"/result-view?tracks=qr_scan,form_submit&token={test_token}")
        assert res_rv.status_code == 200

    # 4. FormSubmitLog DB 검증
    async with AsyncSessionLocal() as db:
        stmt = select(FormSubmitLog).where(FormSubmitLog.token == test_token)
        log = (await db.execute(stmt)).scalar_one_or_none()
        assert log is not None
        assert log.submitted_email_or_id == "test_emp@company.local"
        # 비밀번호 마스킹 확인 (앞 2자리 남기고 별표 마스킹)
        assert log.masked_password.startswith("Su*")
        assert "SuperSecretPassword123!" not in log.masked_password
        # form_fields에 추가 필드(이름, 휴대폰 번호, 약관 동의) 확인
        assert log.form_fields.get("user_name") == "홍길동"
        assert log.form_fields.get("phone") == "010-9876-5432"
        assert log.form_fields.get("agree_terms") == "on"

