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


async def _make_admin(email="admin@test.local"):
    """테스트용 관리자 계정 생성(이미 변경 완료 상태: temp_password=None)."""
    from app.models.user import User
    from app.core.security import hash_password
    async with AsyncSessionLocal() as s:
        s.add(User(email=email, name="테스트 관리자", is_admin=True,
                   password_hash=hash_password("adminpw123"), temp_password=None))
        await s.commit()
    return email


@pytest.mark.asyncio
async def test_dashboard_requires_admin_login():
    """대시보드는 관리자 로그인 시에만 접근 가능(미인증 시 /login 리다이렉트), static은 공개."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 미인증 → 리다이렉트
        res = await ac.get("/dashboard")
        assert res.status_code == 302
        assert res.headers["location"] == "/login"

        # static 파일은 게이트 대상 아님(공개)
        assert (await ac.get("/static/css/dashboard.css")).status_code == 200

        # 관리자 쿠키 → 정상 접근
        email = await _make_admin()
        ac.cookies.set("rg_login", email)
        res2 = await ac.get("/dashboard")
        assert res2.status_code == 200
        assert "RansomGuard" in res2.text


@pytest.mark.asyncio
async def test_scalar_and_swagger_require_admin():
    """Scalar/Swagger 문서도 관리자 로그인 시에만 접근 가능."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        assert (await ac.get("/scalar")).status_code == 302
        assert (await ac.get("/swagger")).status_code == 302

        email = await _make_admin()
        ac.cookies.set("rg_login", email)
        scalar_res = await ac.get("/scalar")
        assert scalar_res.status_code == 200
        assert "scalar" in scalar_res.text.lower()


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
async def test_pixel_open_tracking():
    """1x1 트래킹 픽셀 요청 시 GIF 바이너리를 반환하고 token으로 사용자를 탐지하여 EMAIL_OPEN을 기록한다"""
    from app.models.email_dispatch import EmailDispatch
    from app.api.v1.tracking import TRANSPARENT_GIF_BYTES

    token = "emt_pixel_open_test_123"
    async with AsyncSessionLocal() as session:
        session.add(EmailDispatch(
            email_token=token,
            user_id=2,
            target_email="gildong.hong@company.com",
            target_name="홍길동",
            template_id="naver_new_env_login",
            subject="[보안] 새 환경 로그인 알림",
            is_simulation=False,
            status="sent",
        ))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        before = (await ac.get("/api/v1/users/2")).json()["security_score"]
        res_open = await ac.get(f"/api/v1/track/pixel?token={token}")
        assert res_open.status_code == 200
        assert res_open.headers["content-type"] == "image/gif"
        assert res_open.content == TRANSPARENT_GIF_BYTES

        events = [e for e in (await ac.get(f"/api/v1/stats/events?token={token}")).json()
                  if e["event_type"] == "email_open"]
        assert len(events) == 1
        assert events[0]["user_id"] == 2
        assert (await ac.get("/api/v1/users/2")).json()["security_score"] == before - 10


@pytest.mark.asyncio
async def test_simulator_pixel_and_click_tracking():
    """시뮬레이터 모의 1x1 픽셀 오픈 및 링크 클릭 트래킹 검증 (is_simulation=true)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res_open = await ac.get("/api/v1/track/pixel?token=emt_sim_test_123&user_email=admin.kim@company.com&is_simulation=true")
        assert res_open.status_code == 200
        assert res_open.headers["content-type"] == "image/gif"

        res_click = await ac.get("/result-view?token=emt_sim_test_click_123&tracks=link_click&user_email=admin.kim@company.com&is_simulation=true")
        assert res_click.status_code == 200

        sim_events = (await ac.get("/api/v1/stats/events?is_simulation=true")).json()
        tokens = {(e["token"], e["event_type"]) for e in sim_events}
        assert ("emt_sim_test_123", "email_open") in tokens
        assert ("emt_sim_test_click_123", "link_click") in tokens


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

        # 2. 미등록 장비 토큰은 수집하지 않음 (러버더키/USB는 등록 장비만 수집)
        res_unreg = await ac.post("/api/v1/track/beacon", json={
            "token": "UNREGISTERED_HARDWARE_DUCKY"
        })
        assert res_unreg.status_code == 200
        assert res_unreg.json()["status"] == "ignored"
        assert res_unreg.json()["recorded"] is False
        assert res_unreg.json()["reason"] == "unregistered_equipment"

        # 3. 토큰 없이는 수집하지 않음
        res_notoken = await ac.post("/api/v1/track/beacon", json={})
        assert res_notoken.status_code == 200
        assert res_notoken.json()["status"] == "ignored"
        assert res_notoken.json()["recorded"] is False


@pytest.mark.asyncio
async def test_beacon_event_type_split_by_equipment():
    """러버더키와 USB 드롭은 서로 다른 이벤트 타입으로 분리 기록된다."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 러버더키(RD-2026-001) -> ducky_beacon
        r1 = await ac.post("/api/v1/track/beacon", json={"token": "RD-2026-001"})
        assert r1.status_code == 200
        assert r1.json()["event_type"] == "ducky_beacon"

        # USB 드롭(USB-2026-A) -> usb_drop
        r2 = await ac.post("/api/v1/track/beacon", json={"token": "USB-2026-A"})
        assert r2.status_code == 200
        assert r2.json()["event_type"] == "usb_drop"
        assert r2.json()["equipment_type"] == "usb_drop"

        # 이벤트 피드에도 각각의 타입으로 기록
        events = (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
        types = {e["event_type"] for e in events}
        assert "ducky_beacon" in types
        assert "usb_drop" in types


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
async def test_qr_scan_logged_separately_and_attributed_by_ip():
    """QR 스캔은 link_click과 별개의 QR_SCAN으로 랜딩 접속 시 기록되고(사용자 미상),
    이후 같은 QR 토큰으로 폼 전송 시 '같은 IP'의 스캔 로그를 본인 것으로 정확히 소급 귀속한다.
    (가장 최근이 아니라 IP가 일치하는 스캔에 귀속되어야 한다.)"""
    # 랜딩 IP 화이트리스트(TRUSTED_IPS=127.0.0.0/8) 안에서 서로 다른 단말 IP를 흉내 낸다.
    ip_victim = "127.0.0.10"   # 폼까지 제출할 실제 피해자 IP
    ip_other = "127.0.0.20"    # 스캔만 하고 제출 안 한 다른 접속 IP (더 최근)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. QR 발급
        gen = await ac.post("/api/v1/qr/generate", json={"poster": "naver-sso", "page": "naver-login"})
        assert gen.status_code == 201
        qr_token = gen.json()["token"]
        assert qr_token.startswith("qr_")

        # 2. 피해자 IP로 스캔(랜딩 접속) -> QR_SCAN(user_id=None)
        land_v = await ac.get(f"/landing/naver-login?tracks=qr_scan&token={qr_token}",
                              headers={"X-Forwarded-For": ip_victim})
        assert land_v.status_code == 200

        # 3. 다른 IP로 더 최근에 스캔 -> QR_SCAN(user_id=None) (이게 '가장 최근')
        land_o = await ac.get(f"/landing/naver-login?tracks=qr_scan&token={qr_token}",
                              headers={"X-Forwarded-For": ip_other})
        assert land_o.status_code == 200

        events = (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
        scans = [e for e in events if e["event_type"] == "qr_scan" and e.get("token") == qr_token]
        assert len(scans) == 2
        assert all(s.get("user_id") is None for s in scans)

        # 4. 피해자 IP로 폼 전송(사용자 식별) -> IP가 같은 스캔에만 귀속
        submit = await ac.post("/api/v1/track/submit", json={
            "token": qr_token,
            "submitted_email_or_id": "admin.kim@company.com",
            "submitted_password": "Sup3rSecret!"
        }, headers={"X-Forwarded-For": ip_victim})
        assert submit.status_code == 200
        assert submit.json()["user_email"] == "admin.kim@company.com"

        events2 = (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
        scans2 = {s["ip_address"]: s for s in events2
                  if s["event_type"] == "qr_scan" and s.get("token") == qr_token}
        assert len(scans2) == 2  # 중복 생성 없음
        # 같은 IP(피해자) 스캔만 귀속, 더 최근이지만 다른 IP 스캔은 미귀속 유지
        assert scans2[ip_victim]["user_id"] is not None
        assert scans2[ip_other]["user_id"] is None


@pytest.mark.asyncio
async def test_result_view_records_unrecorded_email_events_from_tracks():
    """메일 링크가 landing을 거치지 않고 result-view로 바로 접근하는 경우,
    email_token + tracks로 대상 사용자의 미기록 이벤트(개봉/클릭)를 멱등 기록한다."""
    from app.models.email_dispatch import EmailDispatch

    token = "emt_result_view_direct_1"
    async with AsyncSessionLocal() as session:
        session.add(EmailDispatch(
            email_token=token,
            user_id=1,
            target_email="admin.kim@company.com",
            target_name="김보안 (관리자)",
            template_id="naver_new_env_login",
            subject="[보안] 새 환경 로그인 알림",
            is_simulation=False,
            status="sent",
        ))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 메일 클릭 -> result-view 직접 접근 (개봉 + 클릭)
        res = await ac.get(f"/result-view?email_token={token}&tracks=email_open,link_click")
        assert res.status_code == 200

        events = (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
        mine = [e for e in events if e.get("token") == token]
        types = sorted({e["event_type"] for e in mine})
        assert "email_open" in types
        assert "link_click" in types

        def _count(evt):
            return sum(1 for e in mine if e["event_type"] == evt)
        assert _count("link_click") == 1
        assert _count("email_open") == 1

        # 2. 동일 접근 재요청 -> 멱등 (중복 생성 없음)
        res2 = await ac.get(f"/result-view?email_token={token}&tracks=email_open,link_click")
        assert res2.status_code == 200
        events2 = [e for e in (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
                   if e.get("token") == token]
        assert sum(1 for e in events2 if e["event_type"] == "link_click") == 1
        assert sum(1 for e in events2 if e["event_type"] == "email_open") == 1


@pytest.mark.asyncio
async def test_event_logging_order_open_click_submit():
    """이벤트 타임스탬프 순서가 개봉 < 클릭 < 폼제출로 기록된다."""
    from app.models.email_dispatch import EmailDispatch

    token = "emt_order_1"
    async with AsyncSessionLocal() as session:
        session.add(EmailDispatch(
            email_token=token, user_id=7, target_email="woosung.jung@company.com",
            target_name="정우성", template_id="naver_new_env_login",
            subject="[보안] 알림", is_simulation=False, status="sent",
        ))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")  # 개봉+클릭
        await ac.post("/api/v1/track/submit", json={
            "token": token, "is_simulation": False,
            "submitted_email_or_id": "woosung.jung@company.com", "submitted_password": "pw",
        })

        events = [e for e in (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
                  if e.get("token") == token]
        ts = {e["event_type"]: e["timestamp"] for e in events}
        assert "email_open" in ts and "link_click" in ts and "form_submit" in ts
        # 타임스탬프 오름차순: 개봉 < 클릭 < 폼제출
        assert ts["email_open"] < ts["link_click"] < ts["form_submit"]


@pytest.mark.asyncio
async def test_preview_token_logged_as_simulation():
    """템플릿 미리보기 토큰은 landing/폼제출 시 기록하되 '시뮬레이션 데이터'로 분리된다."""
    from app.core.mailer import PREVIEW_EMAIL_TOKEN

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 미리보기 메일 링크 클릭(landing) -> 클릭+개봉 기록(시뮬레이션)
        res = await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={PREVIEW_EMAIL_TOKEN}")
        assert res.status_code == 200

        # 폼 제출 (payload는 is_simulation=false여도 preview 토큰이면 강제 시뮬레이션)
        r = await ac.post("/api/v1/track/submit", json={
            "token": PREVIEW_EMAIL_TOKEN, "is_simulation": False,
            "submitted_email_or_id": "preview@example.com", "submitted_password": "pw1234",
        })
        assert r.status_code == 200
        assert r.json()["is_simulation"] is True

        # 실제 피드(기본)에는 미리보기 이벤트가 안 나온다
        real = [e for e in (await ac.get("/api/v1/stats/events")).json() if e.get("token") == PREVIEW_EMAIL_TOKEN]
        assert real == []

        # 시뮬레이션 포함 피드에는 개봉/클릭/제출이 모두 시뮬레이션으로 기록
        sim = [e for e in (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
               if e.get("token") == PREVIEW_EMAIL_TOKEN]
        types = {e["event_type"] for e in sim}
        assert {"email_open", "link_click", "form_submit"} <= types
        assert all(e["is_simulation"] for e in sim)


@pytest.mark.asyncio
async def test_events_filter_by_user_campaign_token():
    """상세 모달용: /stats/events가 user_id/campaign_id/token으로 관련 이벤트만 필터링한다."""
    from app.models.email_dispatch import EmailDispatch

    token = "emt_filter_1"
    async with AsyncSessionLocal() as session:
        session.add(EmailDispatch(
            email_token=token, user_id=6, target_email="jimin.kang@company.com",
            target_name="강지민", template_id="naver_new_env_login",
            subject="[보안] 알림", is_simulation=False, status="sent",
        ))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 랜딩 접속(클릭+개봉) + 폼 제출로 user 6 / token 이벤트 생성
        await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")
        await ac.post("/api/v1/track/submit", json={
            "token": token, "is_simulation": False,
            "submitted_email_or_id": "jimin.kang@company.com", "submitted_password": "pw",
        })

        # token 필터: 해당 토큰 이벤트만
        by_token = (await ac.get(f"/api/v1/stats/events?include_simulation=true&token={token}")).json()
        assert by_token and all(e["token"] == token for e in by_token)

        # user_id 필터: 해당 사용자 이벤트만
        by_user = (await ac.get("/api/v1/stats/events?include_simulation=true&user_id=6")).json()
        assert by_user and all(e["user_id"] == 6 for e in by_user)

        # 무관한 사용자: 빈 결과
        empty = (await ac.get("/api/v1/stats/events?include_simulation=true&user_id=9999")).json()
        assert empty == []


@pytest.mark.asyncio
async def test_events_filter_by_equipment():
    """장비 상세 모달용: /stats/events가 equipment_id로 해당 장비(device_token/serial)의 이벤트만 반환한다."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 시드된 러버더키(serial: RD-2026-001)로 비콘 수신
        await ac.post("/api/v1/track/beacon", json={"token": "RD-2026-001"})

        eqs = (await ac.get("/api/v1/equipments/")).json()
        eq = next(e for e in eqs if e["serial_number"] == "RD-2026-001")

        evts = (await ac.get(f"/api/v1/stats/events?include_simulation=true&equipment_id={eq['id']}")).json()
        assert evts  # 비콘 이벤트가 잡혀야 함
        allowed = {eq["device_token"], "RD-2026-001"}
        assert all(e["token"] in allowed for e in evts)
        assert any(e["event_type"] == "ducky_beacon" for e in evts)


@pytest.mark.asyncio
async def test_email_open_click_submit_recorded_once_per_token():
    """같은 email_token에 대해 개봉/클릭/폼제출이 각각 최초 1건만 기록된다(재접속·재전송해도 중복 없음)."""
    from app.models.email_dispatch import EmailDispatch

    token = "emt_dedup_all_1"
    async with AsyncSessionLocal() as session:
        session.add(EmailDispatch(
            email_token=token, user_id=5, target_email="yujin.choi@company.com",
            target_name="최유진", template_id="naver_new_env_login",
            subject="[보안] 알림", is_simulation=False, status="sent",
        ))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 랜딩 3회 접속 (클릭+암묵 개봉)
        for _ in range(3):
            await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")
        # 폼 전송 3회
        for _ in range(3):
            await ac.post("/api/v1/track/submit", json={
                "token": token, "is_simulation": False,
                "submitted_email_or_id": "yujin.choi@company.com", "submitted_password": "pw123456",
            })

        events = [e for e in (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
                  if e.get("token") == token]
        counts = {t: sum(1 for e in events if e["event_type"] == t)
                  for t in ("email_open", "link_click", "form_submit")}
        assert counts == {"email_open": 1, "link_click": 1, "form_submit": 1}


@pytest.mark.asyncio
async def test_result_view_mail_open_only_detects_logs_and_scores():
    """메일 오픈만으로 landing 없이 result-view로 바로 접근해도
    email_token으로 사용자 탐지 + EMAIL_OPEN 로깅 + 점수(-10)까지 반영된다."""
    from app.models.email_dispatch import EmailDispatch

    token = "emt_result_view_open_only_1"
    async with AsyncSessionLocal() as session:
        session.add(EmailDispatch(
            email_token=token,
            user_id=4,
            target_email="minsu.park@company.com",
            target_name="박민수",
            template_id="naver_new_env_login",
            subject="[보안] 새 환경 로그인 알림",
            is_simulation=False,
            status="sent",
        ))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        before = (await ac.get("/api/v1/users/4")).json()["security_score"]

        # 메일 오픈만 -> result-view 직접 접근 (tracks=email_open)
        res = await ac.get(f"/result-view?email_token={token}&tracks=email_open")
        assert res.status_code == 200

        # 1) 로깅 + 사용자 탐지: EMAIL_OPEN이 user_id=4로 기록
        events = [e for e in (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
                  if e.get("token") == token]
        opens = [e for e in events if e["event_type"] == "email_open"]
        assert len(opens) == 1
        assert opens[0]["user_id"] == 4

        # 2) 점수화: 개봉 -10 반영
        after = (await ac.get("/api/v1/users/4")).json()["security_score"]
        assert after == before - 10

        # 3) 멱등: 재접근해도 중복 기록·추가 감점 없음
        await ac.get(f"/result-view?email_token={token}&tracks=email_open")
        events2 = [e for e in (await ac.get("/api/v1/stats/events?include_simulation=true")).json()
                   if e.get("token") == token and e["event_type"] == "email_open"]
        assert len(events2) == 1
        assert (await ac.get("/api/v1/users/4")).json()["security_score"] == before - 10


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
        assert (await ac.get("/api/v1/users/1")).json()["security_score"] == before - 30

        # overview 집계에 wifi_connect_count 반영
        ov = (await ac.get("/api/v1/stats/overview?include_simulation=true")).json()
        assert ov["wifi_connect_count"] >= 1


@pytest.mark.asyncio
async def test_wifi_pro_tracking_and_isolation():
    """
    Wi-Fi Pro(/api/v1/track/wifi-pro) 엔드포인트 검증:
    1. send_pro_update 페이로드(bssid, mac_or_serial, ssid, ip, hostname, dns_queries, packets, bytes, connected_seconds) 수집
    2. 대시보드 메인 이벤트 피드(/api/v1/stats/events) 및 KPI 오버뷰(/api/v1/stats/overview)에 집계되지 않음
    3. GET /api/v1/track/wifi-pro 로 MAC/SSID/BSSID별 상세 로그 목록 조회 가능
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ov_before = (await ac.get("/api/v1/stats/overview?include_simulation=true")).json()
        events_before = (await ac.get("/api/v1/stats/events?include_simulation=true&limit=200")).json()
        user_before = (await ac.get("/api/v1/users/1")).json()["security_score"]

        payload = {
            "bssid": "00:13:37:AA:BB:CC",
            "mac_or_serial": "AA:BB:CC:DD:EE:01",  # 김보안 소유 기기
            "ssid": "Company_Free_WiFi",
            "ip": "192.168.4.25",
            "hostname": "sec-admin-laptop",
            "dns_queries": ["naver.com", "intranet.company.com", "mail.google.com"],
            "packets": 342,
            "bytes": 184520,
            "connected_seconds": 48.3,
        }
        res = await ac.post("/api/v1/track/wifi-pro", json=payload)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "recorded"
        assert body["recorded"] is True
        assert body["mac_or_serial"] == "AA:BB:CC:DD:EE:01"
        assert body["dns_queries_count"] == 3
        assert body["user_id"] == 1
        assert body["user_name"] == "김보안 (관리자)"

        # 메인 이벤트 목록이나 KPI 통계, 사용자 보안 점수에는 영향을 주지 않아야 함
        ov_after = (await ac.get("/api/v1/stats/overview?include_simulation=true")).json()
        events_after = (await ac.get("/api/v1/stats/events?include_simulation=true&limit=200")).json()
        user_after = (await ac.get("/api/v1/users/1")).json()["security_score"]
        assert ov_after["total_events"] == ov_before["total_events"]
        assert len(events_after) == len(events_before)
        assert user_after == user_before

        # wifi_connect 이벤트 클릭 시 호출되는 상세 목록 조회 검증
        pro_res = await ac.get("/api/v1/track/wifi-pro", params={"mac_or_serial": "AA:BB:CC:DD:EE:01"})
        assert pro_res.status_code == 200
        pro_logs = pro_res.json()
        assert len(pro_logs) == 1
        log = pro_logs[0]
        assert log["bssid"] == "00:13:37:AA:BB:CC"
        assert log["ssid"] == "Company_Free_WiFi"
        assert log["ip"] == "192.168.4.25"
        assert log["hostname"] == "sec-admin-laptop"
        assert log["dns_queries"] == ["naver.com", "intranet.company.com", "mail.google.com"]
        assert log["packets"] == 342
        assert log["bytes"] == 184520
        assert log["connected_seconds"] == 48.3
        assert log["user_id"] == 1


@pytest.mark.asyncio
async def test_form_submit_logs_tracking_and_masking():
    """
    폼 전송(/api/v1/track/submit) 상세 입력값 로깅 검증:
    1. 입력된 이메일(submitted_email_or_id)은 마스킹 없이 원본 그대로 FormSubmitLog에 저장
    2. 입력된 비밀번호(submitted_password)는 앞 2자리만 남기고 일부 마스킹하여 저장
    3. 메인 대시보드 EventLog.payload_details에는 입력 계정/패스워드가 직접 노출되지 않고,
       GET /api/v1/track/submit-logs 를 통해 클릭 시 상세 목록으로 조회 가능
    4. 동일 토큰으로 여러 번 폼을 제출하더라도 메인 이벤트(EventLog)는 1건으로 유지되지만,
       상세 입력 로그(FormSubmitLog)에는 각 제출 시도가 모두 기록됨
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        token = "emt_form_detail_test_01"
        r1 = await ac.post("/api/v1/track/submit", json={
            "token": token,
            "submitted_email_or_id": "gildong.hong@company.com",
            "submitted_password": "MySecretPassword123!",
            "form_fields": {"keep_login": "on"},
            "is_simulation": False,
        })
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["submitted_email_or_id"] == "gildong.hong@company.com"
        assert b1["masked_password"] == "My******************"

        # 동일 토큰으로 두 번째 다른 비밀번호 입력 시도
        r2 = await ac.post("/api/v1/track/submit", json={
            "token": token,
            "submitted_email_or_id": "gildong.hong@company.com",
            "submitted_password": "SecondTry99!",
            "is_simulation": False,
        })
        assert r2.status_code == 200

        # 메인 대시보드 이벤트(EventLog)에는 1건만 존재하며, payload_details에 비밀번호나 입력 계정이 직접 담기지 않음
        main_events = (await ac.get(f"/api/v1/stats/events?token={token}")).json()
        form_events = [e for e in main_events if e["event_type"] == "form_submit"]
        assert len(form_events) == 1
        assert "masked_password" not in (form_events[0].get("payload_details") or {})
        assert "submitted_email_or_id" not in (form_events[0].get("payload_details") or {})

        # 폼 전송 이벤트 클릭 시 호출되는 상세 로그 API에서는 2건 모두 조회됨 (이메일 마스킹 없음, 패스워드 일부 마스킹)
        logs_res = await ac.get("/api/v1/track/submit-logs", params={"token": token})
        assert logs_res.status_code == 200
        logs = logs_res.json()
        assert len(logs) == 2
        assert logs[0]["submitted_email_or_id"] == "gildong.hong@company.com"
        assert logs[0]["masked_password"] == "Se**********"
        assert logs[1]["submitted_email_or_id"] == "gildong.hong@company.com"
        assert logs[1]["masked_password"] == "My******************"
        assert logs[1]["form_fields"] == {"keep_login": "on"}


@pytest.mark.asyncio
async def test_wifi_dedicated_page_and_event_type_filter():
    """
    피싱 훈련 하위 Wi-Fi 전용 로그 조회 페이지(/wifi) 및 event_type=wifi_connect 필터 검증:
    1. /wifi 페이지가 관리자 인증 시 정상 렌더링됨
    2. GET /api/v1/stats/events?event_type=wifi_connect 호출 시 wifi_connect 메인 이벤트만 반환됨 (wifi-pro는 미포함)
    """
    email = await _make_admin("wifi_admin@test.local")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ac.cookies.set("rg_login", email)
        page_res = await ac.get("/wifi")
        assert page_res.status_code == 200
        assert "Wi-Fi 접속 로그" in page_res.text
        assert "wifiEventLogTableBody" in page_res.text

        # wifi_connect 1건 + wifi-pro 1건 추가 전송
        await ac.post("/api/v1/track/wifi", json={
            "token": "WP-2026-X",
            "mac_or_serial": "AA:BB:CC:DD:EE:01",
            "ssid": "Corp_Guest_WiFi",
            "bssid": "00:13:37:11:22:33",
        })
        await ac.post("/api/v1/track/wifi-pro", json={
            "bssid": "00:13:37:11:22:33",
            "mac_or_serial": "AA:BB:CC:DD:EE:01",
            "ssid": "Corp_Guest_WiFi",
            "ip": "10.0.0.15",
            "hostname": "admin-pc",
            "dns_queries": ["portal.company.com"],
            "packets": 55,
            "bytes": 12040,
            "connected_seconds": 12.4,
        })

        # event_type=wifi_connect 조회 시 메인 wifi_connect 이벤트만 반환되어야 함
        ev_res = await ac.get("/api/v1/stats/events", params={"event_type": "wifi_connect", "include_simulation": "true"})
        assert ev_res.status_code == 200
        wifi_events = ev_res.json()
        assert len(wifi_events) >= 2  # 시드 1건 + 방금 전송 1건
        assert all(e["event_type"] == "wifi_connect" for e in wifi_events)


@pytest.mark.asyncio
async def test_result_view_redirect_and_download_behavior():
    """
    result-view 페이지의 redirect_url(또는 redirect) 및 download_notice_file(또는 download) 동작 검증:
    1. redirect_url이 있을 때 result-view가 화면 렌더링/깜빡임 없이 즉시 HTTP 303 Redirect로 대상 URL로 이동함
    2. redirect_url이 없을 때 정상 200 OK로 결과 안내 페이지가 노출됨
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res1 = await ac.get("/result-view?redirect_url=https://nid.naver.com", follow_redirects=False)
        assert res1.status_code == 303
        assert res1.headers["location"] == "https://nid.naver.com"

        res2 = await ac.get("/result-view?download_notice_file=true")
        assert res2.status_code == 200
        assert 'id="downloadLink"' in res2.text


@pytest.mark.asyncio
async def test_form_submit_error_msg_behavior():
    """
    폼 제출 에러 안내 문구(error_msg) 동작 검증:
    1. 캠페인 미설정 시 기본 안내 문구("에러: 잠시 오류가 발생했습니다. 다시 시도해 주세요.")가 서버에서 반환됨
    2. 캠페인 생성 시 설정한 커스텀 error_msg가 있을 때 해당 문구가 반환됨
    3. 이메일 템플릿 렌더 시 redirect_url과 함께 &error_msg 파라미터가 안전하게 인코딩되어 포함됨
    4. form_submit.html 스크립트에서 replace result view URL 생성 시 error_msg key가 제거되는 로직이 포함됨
    """
    from app.core.mailer import DEFAULT_SUBMIT_ERROR_MSG, render_email_template
    from app.models.campaign import Campaign, CampaignStatus
    from app.models.email_dispatch import EmailDispatch
    from app.core.database import AsyncSessionLocal

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 일반(미연결) 폼 제출 시 기본값 반환 검증
        res_default = await ac.post("/api/v1/track/submit", json={
            "token": "emt_no_campaign_token",
            "submitted_email_or_id": "test@test.local",
            "submitted_password": "pw1",
        })
        assert res_default.status_code == 200
        assert res_default.json()["error_msg"] == DEFAULT_SUBMIT_ERROR_MSG

        # 2. 커스텀 error_msg가 지정된 캠페인 및 발송 토큰 생성
        custom_msg = "인증 실패: 일시적인 시스템 장애입니다."
        async with AsyncSessionLocal() as session:
            camp = Campaign(
                name="에러 문구 테스트 캠페인",
                template_code="naver_new_env_login",
                redirect_url="https://nid.naver.com",
                error_msg=custom_msg,
                status=CampaignStatus.RUNNING,
            )
            session.add(camp)
            await session.commit()
            await session.refresh(camp)

            dispatch = EmailDispatch(
                email_token="emt_custom_err_token_123",
                target_email="victim@company.com",
                target_name="피해직원",
                template_id="naver_new_env_login",
                subject="새로운 환경 로그인 알림",
                campaign_id=camp.id,
                status="sent",
            )
            session.add(dispatch)
            await session.commit()

        # 3. 해당 캠페인 토큰으로 폼 제출 시 캠페인의 커스텀 error_msg 반환 검증
        res_custom = await ac.post("/api/v1/track/submit", json={
            "token": "emt_custom_err_token_123",
            "submitted_email_or_id": "victim@company.com",
            "submitted_password": "pw2",
        })
        assert res_custom.status_code == 200
        assert res_custom.json()["error_msg"] == custom_msg

        # 4. render_email_template 렌더 시 error_msg 파라미터 주입 검증
        rendered = render_email_template(
            target_name="피해직원",
            target_email="victim@company.com",
            base_url="http://test.local",
            email_token="emt_custom_err_token_123",
            template_id="naver_new_env_login",
            redirect_url="https://nid.naver.com",
            error_msg=custom_msg,
        )
        assert "redirect_url=https://nid.naver.com" in rendered
        assert "error_msg=" in rendered

        # 5. form_submit.html 내용에 result view URL 생성 시 error_msg key를 제거하는 로직 확인
        script_res = await ac.get("/landing/naver-login?tracks=link_click&token=emt_custom_err_token_123")
        assert script_res.status_code == 200
        assert 'searchParams.delete("error_msg")' in script_res.text
        assert 'searchParams.delete("error")' in script_res.text


@pytest.mark.asyncio
async def test_poster_paper_sizes_and_print_toolbar():
    """포스터 페이지(/poster/{slug})에서 여백 없는 인쇄(@page margin: 0), 반응형 비례 단위, 고해상도 QR 생성이 정상 렌더링된다."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/poster/naver-sso")
        assert res.status_code == 200
        html = res.text
        assert "포스터 출력 안내" in html
        assert "포스터 인쇄 (여백 없음)" in html
        assert "margin: 0 !important" in html
        assert "min(" in html
        assert "vh" in html
        assert "800" in html  # 초고해상도 QR 생성 (width: 800)

        # wifi-event 포스터도 확인
        res_wifi = await ac.get("/poster/wifi-event")
        assert res_wifi.status_code == 200
        assert "고속 무료 Wi-Fi" in res_wifi.text


@pytest.mark.asyncio
async def test_dynamic_security_warning_download():
    """tracks에 따라 맞춤형 보안 경고문이 동적으로 생성되고, 파일명이 ransomguard_security_warning.txt로 유지된다."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. QR 스캔 경로: 큐싱/QR 관련 내용만 생성되고 USB/Wi-Fi/이메일 내용은 노출되지 않음
        qr_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=qr_scan&token=qr_sample_123")
        assert qr_res.status_code == 200
        assert 'filename="ransomguard_security_warning.txt"' in qr_res.headers["content-disposition"]
        qr_text = qr_res.text
        assert "큐싱" in qr_text or "QR 코드" in qr_text
        assert "USB" not in qr_text
        assert "무선 네트워크" not in qr_text

        # 2. USB 드롭 경로: BadUSB/분실 매체 관련 내용만 생성
        usb_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=usb_drop&token=tr_eq_usb_1")
        assert usb_res.status_code == 200
        usb_text = usb_res.text
        assert "USB" in usb_text
        assert "BadUSB" in usb_text
        assert "큐싱" not in usb_text
        assert "무선 네트워크" not in usb_text

        # 3. Wi-Fi 경로: 비인가 무선 네트워크 관련 내용만 생성
        wifi_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=wifi_connect&token=WP-2026-X")
        assert wifi_res.status_code == 200
        wifi_text = wifi_res.text
        assert "무선 네트워크" in wifi_text or "Wi-Fi" in wifi_text
        assert "USB" not in wifi_text
        assert "큐싱" not in wifi_text

        # 4. 피싱 메일 경로: 이메일 피싱 및 계정 탈취 관련 내용만 생성
        email_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=email_open,link_click&token=emt_sample_123")
        assert email_res.status_code == 200
        email_text = email_res.text
        assert "스피어피싱" in email_text or "이메일" in email_text
        assert "USB" not in email_text
        assert "무선 네트워크" not in email_text

        # 5. 다중 트랙 (QR 스캔 + 폼 제출): QR/큐싱과 자격증명/비밀번호 탈취가 모두 포함되고, 다른 훈련(USB, Wi-Fi)은 노출되지 않음
        multi_qr_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=qr_scan,form_submit&token=qr_sample_123")
        assert multi_qr_res.status_code == 200
        multi_qr_text = multi_qr_res.text
        assert "큐싱" in multi_qr_text or "QR 코드" in multi_qr_text
        assert "자격증명" in multi_qr_text or "비밀번호" in multi_qr_text or "계정 정보" in multi_qr_text
        assert "USB" not in multi_qr_text
        assert "무선 네트워크" not in multi_qr_text

        # 6. 다중 트랙 (이메일 개봉 + 링크 클릭 + 폼 제출): 이메일/피싱 링크 및 자격증명 탈취가 모두 포함
        multi_email_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=email_open,link_click,form_submit&token=emt_sample_123")
        assert multi_email_res.status_code == 200
        multi_email_text = multi_email_res.text
        assert "이메일" in multi_email_text or "스피어피싱" in multi_email_text
        assert "자격증명" in multi_email_text or "비밀번호" in multi_email_text
        assert "USB" not in multi_email_text
        assert "무선 네트워크" not in multi_email_text

        # 7. Wi-Fi + 폼 제출: 사칭 사이트로 한정하지 않고 자체/연결 웹페이지 인증 폼 제출 표현 포함
        wifi_submit_res = await ac.get("/download/ransomguard_security_warning.txt?tracks=wifi_connect,form_submit&token=WP-2026-X")
        assert wifi_submit_res.status_code == 200
        wifi_submit_text = wifi_submit_res.text
        assert "무선 네트워크" in wifi_submit_text
        assert "자격증명" in wifi_submit_text or "비밀번호" in wifi_submit_text
        assert "사칭 웹페이지" not in wifi_submit_text

        # 8. 사내 보안팀 문의 이메일이 settings 동적 구성(security_contact_email)으로 주입되는지 확인
        assert settings.security_contact_email in multi_email_text
        assert "security@company.com" not in multi_email_text or settings.security_contact_email == "security@company.com"

        # 9. result-view 페이지에서 download_url이 올바른 tracks와 함께 렌더링되는지 확인
        rv_res = await ac.get("/result-view?tracks=qr_scan,form_submit&download_notice_file=true&token=qr_sample_123")
        assert rv_res.status_code == 200
        assert "/download/ransomguard_security_warning.txt?tracks=qr_scan%2Cform_submit" in rv_res.text or \
               "/download/ransomguard_security_warning.txt?tracks=qr_scan,form_submit" in rv_res.text
        assert "token=qr_sample_123" in rv_res.text
        assert 'download="ransomguard_security_warning.txt"' in rv_res.text
