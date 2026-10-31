import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.api.v1.tracking import TRANSPARENT_GIF_BYTES


@pytest.mark.asyncio
async def test_email_send_simulation_mode():
    """고유 email_token 생성 및 모의 시뮬레이션 이메일 발송 API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post("/api/v1/emails/send", json={
            "target_email": "test.user@company.com",
            "target_name": "테스트사용자",
            "subject": "[긴급] 테스트 보안 인증",
            "template_id": "naver_new_env_login",
            "is_simulation": True
        })
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "success"
        assert data["sent"] is True
        assert data["to"] == "test.user@company.com"
        assert "email_token" in data
        assert data["email_token"].startswith("emt_")


@pytest.mark.asyncio
async def test_email_dispatch_and_pixel_open_tracking():
    """이메일 발송 시 생성된 email_token 기반 1x1 픽셀 개봉(open) 감지, 사용자 탐지 및 감점 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        before_score = (await ac.get("/api/v1/users/1")).json()["security_score"]

        # 1. 훈련 메일 발송 (User ID 1 = admin.kim@company.com, 실제 훈련 모드)
        send_res = await ac.post("/api/v1/emails/send", json={
            "user_id": 1,
            "template_id": "naver_new_env_login",
            "subject": "[인사팀] 연봉 조정 안내",
            "is_simulation": False
        })
        assert send_res.status_code == 200
        email_token = send_res.json()["email_token"]

        # 2. 이메일 개봉 (1x1 트래킹 픽셀 요청)
        open_res = await ac.get(f"/api/v1/track/pixel?token={email_token}")
        assert open_res.status_code == 200
        assert open_res.headers["content-type"] == "image/gif"
        assert open_res.content == TRANSPARENT_GIF_BYTES

        # 3. 이벤트 기록 및 사용자 탐지 확인 (EMAIL_OPEN, user_id=1, 감점 -10)
        events = (await ac.get(f"/api/v1/stats/events?token={email_token}")).json()
        opens = [e for e in events if e["event_type"] == "email_open"]
        assert len(opens) == 1
        assert opens[0]["user_id"] == 1
        assert (await ac.get("/api/v1/users/1")).json()["security_score"] == before_score - 10

        # 4. 동일 토큰으로 픽셀 재요청 시 멱등 보장 (중복 기록/감점 없음)
        open_res2 = await ac.get(f"/api/v1/track/pixel?token={email_token}")
        assert open_res2.status_code == 200
        events2 = (await ac.get(f"/api/v1/stats/events?token={email_token}")).json()
        assert sum(1 for e in events2 if e["event_type"] == "email_open") == 1
        assert (await ac.get("/api/v1/users/1")).json()["security_score"] == before_score - 10


@pytest.mark.asyncio
async def test_email_send_registered_user():
    """등록된 user_id 지정 이메일 발송 API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        user_res = await ac.get("/api/v1/users/1")
        user_email = user_res.json()["email"] if user_res.status_code == 200 else "admin.kim@company.com"

        res = await ac.post("/api/v1/emails/send", json={
            "user_id": 1,
            "subject": "[보안공지] 계정 점검",
            "is_simulation": True
        })
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "success"
        assert data["to"] == user_email
        assert "email_token" in data
        assert data["email_token"].startswith("emt_")


@pytest.mark.asyncio
async def test_list_email_templates():
    """템플릿 목록 조회 API 테스트 (현재 미끼 템플릿: 네이버 새환경 로그인, 카카오 비밀번호 변경 2종)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/emails/templates")
        assert res.status_code == 200
        templates = res.json()
        tmpl_ids = [t["id"] for t in templates]
        assert len(templates) == 2
        assert "naver_new_env_login" in tmpl_ids
        assert "kakao_password_changed" in tmpl_ids
        assert all("name" in t for t in templates)


@pytest.mark.asyncio
async def test_email_template_preview_excludes_pixel():
    """미끼 템플릿 미리보기 API는 1x1 트래킹 픽셀을 삽입하지 않아 미리보기 열람이 개봉으로 집계되지 않는다"""
    from app.core.mailer import render_email_template
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/emails/template/preview?template_id=naver_new_env_login")
        assert res.status_code == 200
        assert "홍길동" in res.text
        assert "새로운 환경에서" in res.text
        assert "/api/v1/track/pixel" not in res.text

    # 실제 발송 렌더링에는 1x1 트래킹 픽셀이 포함됨
    real_html = render_email_template(
        target_name="홍길동",
        target_email="hong@company.com",
        base_url="http://localhost:8000",
        email_token="emt_test_pixel_123",
        template_id="naver_new_env_login",
        is_preview=False,
    )
    assert "/api/v1/track/pixel?token=emt_test_pixel_123" in real_html
