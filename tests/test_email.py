import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from app.main import app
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
async def test_email_send_simulation_mode():
    """고유 email_token 생성 및 모의 시뮬레이션 이메일 발송 API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post("/api/v1/emails/send", json={
            "target_email": "test.user@company.com",
            "target_name": "테스트사용자",
            "subject": "[긴급] 테스트 보안 인증",
            "template_id": "security_notice",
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
            "template_id": "hr_salary_update",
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
    """템플릿 목록 조회 API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/emails/templates")
        assert res.status_code == 200
        templates = res.json()
        assert len(templates) >= 6
        tmpl_ids = [t["id"] for t in templates]
        assert "security_notice" in tmpl_ids
        assert "campaign_annual_training" in tmpl_ids

        # 1. phishing 전용 템플릿 필터링
        email_res = await ac.get("/api/v1/emails/templates?type=phishing")
        assert email_res.status_code == 200
        email_tmpls = email_res.json()
        assert all(t["type"] == "phishing" for t in email_tmpls)
        assert len(email_tmpls) == 3

        # 2. campaign 전용 템플릿 필터링
        campaign_res = await ac.get("/api/v1/emails/templates?type=campaign")
        assert campaign_res.status_code == 200
        campaign_tmpls = campaign_res.json()
        assert all(t["type"] == "campaign" for t in campaign_tmpls)
        assert len(campaign_tmpls) == 3


@pytest.mark.asyncio
async def test_email_template_preview():
    """다중 템플릿 실시간 HTML 미리보기 API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 기본 템플릿
        res1 = await ac.get("/api/v1/emails/template/preview?template_id=security_notice")
        assert res1.status_code == 200
        assert "[긴급] 사내 계정 보안 인증 업데이트" in res1.text

        # 2. 인사팀 연봉 조정 템플릿
        res2 = await ac.get("/api/v1/emails/template/preview?template_id=hr_salary_update")
        assert res2.status_code == 200
        assert "성과급 및 연봉 조정 내역" in res2.text

        # 3. 해외 미승인 접속 경고 템플릿
        res3 = await ac.get("/api/v1/emails/template/preview?template_id=security_incident_warning")
        assert res3.status_code == 200
        assert "해외 미승인 로그인 시도 감지" in res3.text


