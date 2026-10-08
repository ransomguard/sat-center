import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings
from app.core.database import engine, Base, AsyncSessionLocal
from app.core.seed import seed_initial_data


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as session:
        await seed_initial_data(session)


@pytest.mark.asyncio
async def test_root_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/")
    assert response.status_code == 307 or response.status_code == 200


@pytest.mark.asyncio
async def test_dashboard_and_static_files():
    """대시보드 HTML 및 static CSS 파일 서빙 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/dashboard")
        assert res.status_code == 200
        assert "RansomGuard" in res.text

        css_res = await ac.get("/static/css/dashboard.css")
        assert css_res.status_code == 200


@pytest.mark.asyncio
async def test_scalar_and_swagger_docs():
    """Scalar API Reference 및 Swagger UI 엔드포인트 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        scalar_res = await ac.get("/scalar")
        assert scalar_res.status_code == 200
        assert "scalar" in scalar_res.text.lower()

        swagger_res = await ac.get("/swagger")
        assert swagger_res.status_code == 200


@pytest.mark.asyncio
async def test_seeded_ten_users_and_phishing_events():
    """시드 생성된 임시 사용자 10명 및 러버더키/피싱 메일 클릭 임시 데이터 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 임시 사용자 목록 (총 10명)
        users_res = await ac.get("/api/v1/users/")
        assert users_res.status_code == 200
        users_data = users_res.json()
        assert len(users_data) == 10

        # 2. 통계 오버뷰에 이메일 개봉, 클릭, 폼제출, 러버더키 비콘 수치가 올바르게 반영되었는지 검증
        stats_res = await ac.get("/api/v1/stats/overview")
        assert stats_res.status_code == 200
        stats = stats_res.json()
        assert stats["total_users"] == 10
        assert stats["email_open_count"] >= 3
        assert stats["link_click_count"] >= 3
        assert stats["form_submit_count"] >= 2
        assert stats["ducky_beacon_count"] >= 3

        # 3. 최근 감지된 이벤트 피드 검증
        events_res = await ac.get("/api/v1/stats/events")
        assert events_res.status_code == 200
        events_data = events_res.json()
        assert len(events_data) >= 10


@pytest.mark.asyncio
async def test_include_simulation_toggle_query():
    """시뮬레이션 모의 핑 데이터 포함(include_simulation=true) 조회 기능 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 시뮬레이션 모의 핑 전송
        res_sim = await ac.post("/api/v1/track/beacon", json={"token": "RD-2026-001", "is_simulation": True})
        assert res_sim.status_code == 200

        # 2. include_simulation=false (기본값) 통계 조회 -> 시뮬레이션 미포함
        res_false = await ac.get("/api/v1/stats/overview?include_simulation=false")
        assert res_false.status_code == 200
        count_false = res_false.json()["total_events"]

        # 3. include_simulation=true 통계 조회 -> 시뮬레이션 데이터 포함하여 건수 증가 확인
        res_true = await ac.get("/api/v1/stats/overview?include_simulation=true")
        assert res_true.status_code == 200
        count_true = res_true.json()["total_events"]

        assert count_true > count_false


@pytest.mark.asyncio
async def test_mailtrap_open_webhook_tracking():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Mailtrap open 웹훅 수신 테스트
        res_open = await ac.post("/api/v1/webhooks/mailtrap", json={
            "event": "open",
            "email": "admin.kim@company.com",
            "custom_variables": {"email_token": "emt_sim_test_123"}
        })
        assert res_open.status_code == 200
        assert res_open.json()["status"] == "success"


@pytest.mark.asyncio
async def test_mailtrap_click_webhook_tracking():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Mailtrap click 웹훅 수신 테스트
        res_click = await ac.post("/api/v1/webhooks/mailtrap", json={
            "event": "click",
            "email": "admin.kim@company.com",
            "custom_variables": {"email_token": "emt_sim_test_click_123"}
        })
        assert res_click.status_code == 200
        assert res_click.json()["status"] == "success"


@pytest.mark.asyncio
async def test_ducky_beacon_tracking():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 등록된 러버더키 장비 시리얼 (RD-2026-001) -> 수집 성공
        res_valid = await ac.post("/api/v1/track/beacon", json={
            "token": "RD-2026-001"
        })
        assert res_valid.status_code == 200
        assert res_valid.json()["status"] == "recorded"
        assert res_valid.json()["recorded"] is True

        # 2. 미등록 장비 ID도 수집됨 (토큰 선택적 변경)
        res_unreg = await ac.post("/api/v1/track/beacon", json={
            "token": "UNREGISTERED_HARDWARE_DUCKY"
        })
        assert res_unreg.status_code == 200
        assert res_unreg.json()["status"] == "recorded"
        assert res_unreg.json()["recorded"] is True

        # 3. 토큰 없이도 수집됨
        res_notoken = await ac.post("/api/v1/track/beacon", json={})
        assert res_notoken.status_code == 200
        assert res_notoken.json()["status"] == "recorded"
        assert res_notoken.json()["recorded"] is True


@pytest.mark.asyncio
async def test_post_body_tracking_all_types():
    """모든 트래킹 엔드포인트 URL 토큰 제거 및 POST body token 수신 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. /track/submit POST body 요청 (폼 제출 당함 로깅)
        res_submit = await ac.post("/api/v1/track/submit", json={
            "token": "RD-2026-001"
        })
        assert res_submit.status_code == 200
        assert res_submit.json()["status"] == "recorded"

        # 2. /track/beacon POST body 요청 (러버더키 꽂힘 당함 로깅)
        res_beacon = await ac.post("/api/v1/track/beacon", json={
            "token": "RD-2026-001"
        })
        assert res_beacon.status_code == 200
        assert res_beacon.json()["status"] == "recorded"


@pytest.mark.asyncio
async def test_endpoint_specific_payload_schemas():
    """엔드포인트별 분리된 전용 Payload 스키마 (FormSubmitPayload, DuckyBeaconPayload) 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Form submit with FormSubmitPayload (token, user_email, is_simulation)
        res_submit = await ac.post("/api/v1/track/submit", json={
            "token": "RD-2026-001",
            "user_email": "gildong.hong@company.com",
            "is_simulation": True
        })
        assert res_submit.status_code == 200
        assert res_submit.json()["status"] == "recorded"

        # 2. Beacon with DuckyBeaconPayload (token, mac_or_serial, is_simulation)
        res_beacon = await ac.post("/api/v1/track/beacon", json={
            "token": "RD-2026-001",
            "mac_or_serial": "MAC-ADMIN-MBP",
            "is_simulation": False
        })
        assert res_beacon.status_code == 200
        assert res_beacon.json()["status"] == "recorded"


@pytest.mark.asyncio
async def test_user_detection_via_body_email():
    """Body의 user_email을 통한 사용자 자동 탐지 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post("/api/v1/track/submit", json={
            "token": "RD-2026-001",
            "user_email": "admin.kim@company.com"
        })
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "recorded"
        assert data["user_email"] == "admin.kim@company.com"
        assert data["user_name"] == "김보안 (관리자)"


@pytest.mark.asyncio
async def test_user_detection_via_mac_or_serial():
    """Body의 mac_or_serial을 통한 타깃 기기(Device) 소유 사용자 자동 탐지 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post("/api/v1/track/beacon", json={
            "token": "RD-2026-001",
            "mac_or_serial": "AA:BB:CC:DD:EE:01"
        })
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "recorded"
        assert data["user_email"] == "admin.kim@company.com"
        assert data["user_name"] == "김보안 (관리자)"


@pytest.mark.asyncio
async def test_user_detection_via_request_headers():
    """Request Header(X-User-Email)를 통한 사용자 자동 탐지 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"X-User-Email": "chulsoo.kim@company.com"}
        res = await ac.post("/api/v1/track/submit", json={
            "token": "RD-2026-001"
        }, headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "recorded"
        assert data["user_email"] == "chulsoo.kim@company.com"
        assert data["user_name"] == "김철수"






@pytest.mark.asyncio
async def test_wifi_connect_tracking():
    """악성/훈련용 Wi-Fi 접속 탐지 수집 검증 (토큰 선택적: 미등록/누락도 수집)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 등록된 Wi-Fi Pineapple 장비 시리얼(WP-2026-X) + 단말 MAC으로 소유자 탐지
        res_valid = await ac.post("/api/v1/track/wifi", json={
            "token": "WP-2026-X",
            "mac_or_serial": "AA:BB:CC:DD:EE:01",  # 김보안 관제용 PC
            "ssid": "Company_Free_WiFi",
            "bssid": "00:13:37:AA:BB:CC"
        })
        assert res_valid.status_code == 200
        body = res_valid.json()
        assert body["status"] == "recorded"
        assert body["recorded"] is True
        assert body["ssid"] == "Company_Free_WiFi"
        assert body["user_name"] == "김보안 (관리자)"

        # 2. 미등록 장비 토큰도 수집됨
        res_unreg = await ac.post("/api/v1/track/wifi", json={"token": "UNREGISTERED_AP"})
        assert res_unreg.status_code == 200
        assert res_unreg.json()["status"] == "recorded"
        assert res_unreg.json()["recorded"] is True

        # 3. 토큰 없이도 수집됨
        res_notoken = await ac.post("/api/v1/track/wifi", json={"ssid": "Free_Airport_WiFi"})
        assert res_notoken.status_code == 200
        assert res_notoken.json()["status"] == "recorded"
        assert res_notoken.json()["recorded"] is True


@pytest.mark.asyncio
async def test_wifi_connect_scores_user():
    """Wi-Fi 접속 탐지 시 탐지된 사용자 보안 점수 -30점 감점"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        before = (await ac.get("/api/v1/users/1")).json()["security_score"]
        await ac.post("/api/v1/track/wifi", json={
            "token": "WP-2026-X",
            "mac_or_serial": "AA:BB:CC:DD:EE:01",  # 김보안 소유 기기
        })
        assert (await ac.get("/api/v1/users/1")).json()["security_score"] == max(0, before - 30)

        # overview 집계에 wifi_connect_count 반영
        ov = (await ac.get("/api/v1/stats/overview?include_simulation=true")).json()
        assert ov["wifi_connect_count"] >= 1
