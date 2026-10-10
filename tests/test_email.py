import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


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
async def test_email_dispatch_and_get_tracking():
    """이메일 발송 시 생성된 email_token 기반 Mailtrap open 및 click 웹훅 트래킹 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 훈련 메일 발송 (User ID 1 = admin.kim@company.com)
        send_res = await ac.post("/api/v1/emails/send", json={
            "user_id": 1,
            "template_id": "naver_new_env_login",
            "subject": "[인사팀] 연봉 조정 안내",
            "is_simulation": True
        })
        assert send_res.status_code == 200
        email_token = send_res.json()["email_token"]

        # 2. 이메일 개봉 (Mailtrap Open Webhook)
        open_res = await ac.post("/api/v1/webhooks/mailtrap", json={
            "event": "open",
            "email": "admin.kim@company.com",
            "custom_variables": {"email_token": email_token}
        })
        assert open_res.status_code == 200
        assert open_res.json()["status"] == "success"

        # 3. 링크 클릭 (Mailtrap Click Webhook)
        click_res = await ac.post("/api/v1/webhooks/mailtrap", json={
            "event": "click",
            "email": "admin.kim@company.com",
            "custom_variables": {"email_token": email_token}
        })
        assert click_res.status_code == 200
        assert click_res.json()["status"] == "success"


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
        # 현재 제공 템플릿: naver_new_env_login, kakao_password_changed (추후 확장 가능)
        assert len(templates) == 2
        assert "naver_new_env_login" in tmpl_ids
        assert "kakao_password_changed" in tmpl_ids
        assert all("name" in t for t in templates)


@pytest.mark.asyncio
async def test_email_template_preview():
    """미끼 템플릿 실시간 HTML 미리보기 API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/emails/template/preview?template_id=naver_new_env_login")
        assert res.status_code == 200
        # 기본 수신자 성명(홍길동) 및 템플릿 본문 문구가 렌더링되는지 검증
        assert "홍길동" in res.text
        assert "새로운 환경에서" in res.text


