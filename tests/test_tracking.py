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
        res_sim = await ac.post("/api/v1/track/pixel", json={"token": "RD-2026-001", "is_simulation": True})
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
async def test_pixel_tracking():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 등록된 훈련 장비 시리얼로 POST body 요청 (수집 성공)
        res_registered = await ac.post("/api/v1/track/pixel", json={"token": "RD-2026-001"})
        assert res_registered.status_code == 200
        data_reg = res_registered.json()
        assert data_reg["status"] == "recorded"
        assert data_reg["recorded"] is True

        # 2. 미등록 디바이스 토큰 POST body 요청 (수집 거부/카운트 제외)
        res_unregistered = await ac.post("/api/v1/track/pixel", json={"token": "unregistered_token_999"})
        assert res_unregistered.status_code == 200
        data_unreg = res_unregistered.json()
        assert data_unreg["status"] == "ignored"
        assert data_unreg["recorded"] is False

        # 3. 시뮬레이션 모의 핑 POST body 요청 (수집 허용)
        res_sim = await ac.post("/api/v1/track/pixel", json={"token": "sim_test_123", "is_simulation": True})
        assert res_sim.status_code == 200
        data_sim = res_sim.json()
        assert data_sim["status"] == "recorded"
        assert data_sim["is_simulation"] is True


@pytest.mark.asyncio
async def test_click_tracking():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 등록된 디바이스 POST body 요청
        res_reg = await ac.post("/api/v1/track/click", json={"token": "RD-2026-001"})
        assert res_reg.status_code == 200
        data = res_reg.json()
        assert data["status"] == "recorded"
        assert data["recorded"] is True

        # 2. 미등록 디바이스 요청 (카운트 제외)
        res_unreg = await ac.post("/api/v1/track/click", json={"token": "unknown_click_token"})
        assert res_unreg.status_code == 200
        data_unreg = res_unreg.json()
        assert data_unreg["status"] == "ignored"
        assert data_unreg["recorded"] is False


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

        # 2. 미등록 장비 ID -> 수집 카운트 제외 (status: ignored)
        res_unreg = await ac.post("/api/v1/track/beacon", json={
            "token": "UNREGISTERED_HARDWARE_DUCKY"
        })
        assert res_unreg.status_code == 200
        assert res_unreg.json()["status"] == "ignored"
        assert res_unreg.json()["recorded"] is False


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
    """엔드포인트별 분리된 전용 Payload 스키마 (EmailPixelPayload, LinkClickPayload, FormSubmitPayload, DuckyBeaconPayload) 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Email open with EmailPixelPayload (token, user_email, is_simulation)
        res_pixel = await ac.post("/api/v1/track/pixel", json={
            "token": "RD-2026-001",
            "user_email": "admin.kim@company.com",
            "is_simulation": False
        })
        assert res_pixel.status_code == 200
        assert res_pixel.json()["status"] == "recorded"

        # 2. Link click with LinkClickPayload (token, user_email, is_simulation)
        res_click = await ac.post("/api/v1/track/click", json={
            "token": "RD-2026-001",
            "user_email": "admin.kim@company.com",
            "is_simulation": False
        })
        assert res_click.status_code == 200
        assert res_click.json()["status"] == "recorded"

        # 3. Form submit with FormSubmitPayload (token, user_email, is_simulation)
        res_submit = await ac.post("/api/v1/track/submit", json={
            "token": "RD-2026-001",
            "user_email": "gildong.hong@company.com",
            "is_simulation": True
        })
        assert res_submit.status_code == 200
        assert res_submit.json()["status"] == "recorded"

        # 4. Beacon with DuckyBeaconPayload (token, mac_or_serial, is_simulation)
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
        res = await ac.post("/api/v1/track/pixel", json={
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
        res = await ac.post("/api/v1/track/click", json={
            "token": "RD-2026-001"
        }, headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "recorded"
        assert data["user_email"] == "chulsoo.kim@company.com"
        assert data["user_name"] == "김철수"




