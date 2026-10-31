import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_campaign_crud_flow():
    """보안 훈련 캠페인 생성, 목록 조회, 상태 변경, 삭제 통합 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Campaign 생성 (redirect_url 포함)
        create_res = await ac.post("/api/v1/campaigns/", json={
            "name": "2026년 2분기 사내 보안 교육 훈련",
            "description": "보안 인식 고취 훈련 프로젝트",
            "target_type": "departments",
            "target_refs": ["정보보안팀"],
            "template_code": "naver_new_env_login",
            "redirect_url": "https://nid.naver.com",
            "error_msg": "인증 오류가 발생했습니다."
        })
        assert create_res.status_code == 201
        campaign = create_res.json()
        campaign_id = campaign["id"]
        assert campaign["name"] == "2026년 2분기 사내 보안 교육 훈련"
        assert campaign["target_type"] == "departments"
        assert campaign["target_department"] == "정보보안팀"  # 요약 문자열
        assert campaign["redirect_url"] == "https://nid.naver.com"
        assert campaign["error_msg"] == "인증 오류가 발생했습니다."
        assert campaign["status"] == "draft"

        # 2. Campaign 목록 조회
        list_res = await ac.get("/api/v1/campaigns/")
        assert list_res.status_code == 200
        campaigns = list_res.json()
        assert any(c["id"] == campaign_id for c in campaigns)

        # 3. Campaign 상태 변경 (draft -> running)
        patch_res = await ac.patch(f"/api/v1/campaigns/{campaign_id}/status", json={
            "status": "running"
        })
        assert patch_res.status_code == 200
        updated = patch_res.json()
        assert updated["status"] == "running"
        assert updated["started_at"] is not None

        # 4. Campaign 삭제
        del_res = await ac.delete(f"/api/v1/campaigns/{campaign_id}")
        assert del_res.status_code == 204

        # 삭제 후 목록에서 제외 확인
        list_res2 = await ac.get("/api/v1/campaigns/")
        campaigns2 = list_res2.json()
        assert not any(c["id"] == campaign_id for c in campaigns2)


@pytest.fixture
def mock_smtp(monkeypatch):
    # 유효 SMTP 설정 (캠페인 실행 전 is_smtp_configured 통과) + 실제 SMTP 호출 차단
    from app.core.config import settings
    monkeypatch.setattr(settings, "SMTP_HOST", "mail.test.local")
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "SMTP_SECURE", True)
    monkeypatch.setattr(settings, "SMTP_USER", "admin@test.local")
    monkeypatch.setattr(settings, "SMTP_PASS", "test_password_123")

    def fake_send(to_email, target_name, subject, html_body):
        return {"sent": True, "method": "smtp", "to": to_email, "message": "mocked"}
    monkeypatch.setattr("app.core.mailer._send_smtp_sync", fake_send)


async def _create_campaign(ac, department="인사팀", template="naver_new_env_login"):
    res = await ac.post("/api/v1/campaigns/", json={
        "name": f"{department} 피싱 훈련",
        "description": "부서 타깃 피싱 작전",
        "target_type": "departments",
        "target_refs": [department],
        "template_code": template,
    })
    assert res.status_code == 201
    return res.json()["id"]


@pytest.mark.asyncio
async def test_campaign_uses_phishing_template_and_metrics_shape(mock_smtp):
    """캠페인은 피싱 템플릿을 미끼로 사용하고, 목록 조회 시 집계 지표(metrics)를 포함한다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cid = await _create_campaign(ac, "인사팀", "naver_new_env_login")
        campaigns = (await ac.get("/api/v1/campaigns/")).json()
        c = next(x for x in campaigns if x["id"] == cid)
        assert c["template_code"] == "naver_new_env_login"
        assert c["metrics"]["total_targets"] == 0  # 아직 미발송


@pytest.mark.asyncio
async def test_campaign_launch_fans_out_to_department(mock_smtp):
    """캠페인 실행 시 대상 부서 임직원 수만큼 피싱 메일(EmailDispatch)이 발송되고 RUNNING 전환"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cid = await _create_campaign(ac, "인사팀", "naver_new_env_login")

        res = await ac.post(f"/api/v1/campaigns/{cid}/launch")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "running"
        assert data["target_count"] == 1  # 시드상 인사팀은 이영희 1명
        assert data["sent_count"] == 1

        # 발송 내역에 campaign 타깃이 생성되었는지
        dispatches = (await ac.get("/api/v1/emails/dispatches")).json()
        campaign_tokens = [d for d in dispatches if d["target_email"] == "younghee.lee@company.com" and d["status"] == "sent"]
        assert len(campaign_tokens) >= 1

        stats = (await ac.get(f"/api/v1/campaigns/{cid}/stats")).json()
        assert stats["total_targets"] == 1


@pytest.mark.asyncio
async def test_campaign_events_linked_and_rates(mock_smtp):
    """실행된 캠페인의 토큰으로 1x1 픽셀 개봉/클릭/제출 발생 시 캠페인 지표(열람/클릭/제출)에 집계된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cid = await _create_campaign(ac, "인사팀", "naver_new_env_login")
        await ac.post(f"/api/v1/campaigns/{cid}/launch")

        dispatches = (await ac.get("/api/v1/emails/dispatches")).json()
        token = next(d["email_token"] for d in dispatches if d["target_email"] == "younghee.lee@company.com")

        # 1x1 픽셀 개봉 + 랜딩 클릭 + 폼 제출
        await ac.get(f"/api/v1/track/pixel?token={token}")
        await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")
        await ac.post("/api/v1/track/submit", json={"token": token, "is_simulation": False, "submitted_password": "pw12345"})

        stats = (await ac.get(f"/api/v1/campaigns/{cid}/stats")).json()
        assert stats["opened"] == 1
        assert stats["clicked"] == 1
        assert stats["submitted"] == 1
        assert stats["open_rate"] == 100.0
        assert stats["click_rate"] == 100.0
        assert stats["submit_rate"] == 100.0


@pytest.mark.asyncio
async def test_completed_campaign_ignores_late_events(mock_smtp):
    """종료된 캠페인의 지각 이벤트는 점수에 반영되지 않고 캠페인 클릭 집계에서도 제외된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cid = await _create_campaign(ac, "인사팀", "naver_new_env_login")
        await ac.post(f"/api/v1/campaigns/{cid}/launch")
        dispatches = (await ac.get("/api/v1/emails/dispatches")).json()
        token = next(d["email_token"] for d in dispatches if d["target_email"] == "younghee.lee@company.com")

        score_before = (await ac.get("/api/v1/users/3")).json()["security_score"]

        # 캠페인 종료 처리
        await ac.patch(f"/api/v1/campaigns/{cid}/status", json={"status": "completed"})

        # 종료 후 지각 클릭
        await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")

        assert (await ac.get("/api/v1/users/3")).json()["security_score"] == score_before  # 점수 불변
        stats = (await ac.get(f"/api/v1/campaigns/{cid}/stats")).json()
        assert stats["clicked"] == 0  # 지각 이벤트 집계 제외


@pytest.mark.asyncio
async def test_campaign_target_modes(mock_smtp):
    """전체/특정 부서/특정 직원 3가지 대상 지정 방식의 발송 대상 수 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 전체 직원 (시드 10명)
        r = await ac.post("/api/v1/campaigns/", json={
            "name": "전사", "target_type": "all", "target_refs": [], "template_code": "naver_new_env_login"})
        all_id = r.json()["id"]
        assert r.json()["target_department"] == "전체"
        assert (await ac.post(f"/api/v1/campaigns/{all_id}/launch")).json()["target_count"] == 10

        # 특정 부서 다중 (정보보안팀 2명 + 인사팀 1명)
        r = await ac.post("/api/v1/campaigns/", json={
            "name": "부서", "target_type": "departments", "target_refs": ["정보보안팀", "인사팀"],
            "template_code": "naver_new_env_login"})
        dept_id = r.json()["id"]
        assert (await ac.post(f"/api/v1/campaigns/{dept_id}/launch")).json()["target_count"] == 3

        # 특정 직원 다중
        r = await ac.post("/api/v1/campaigns/", json={
            "name": "직원", "target_type": "users", "target_refs": [2, 4], "template_code": "naver_new_env_login"})
        user_id = r.json()["id"]
        assert (await ac.post(f"/api/v1/campaigns/{user_id}/launch")).json()["target_count"] == 2


@pytest.mark.asyncio
async def test_campaign_only_dispatch_listing_excludes_sandbox(mock_smtp):
    """캠페인 발송 메일 목록(campaign_only)은 단건 테스트(샌드박스) 발송을 제외한다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cid = await _create_campaign(ac, "인사팀", "naver_new_env_login")
        await ac.post(f"/api/v1/campaigns/{cid}/launch")
        # 단건 테스트(샌드박스) 발송 1건
        await ac.post("/api/v1/emails/send", json={"user_id": 1, "is_simulation": True})

        all_rows = (await ac.get("/api/v1/emails/dispatches")).json()
        camp_rows = (await ac.get("/api/v1/emails/dispatches?campaign_only=true")).json()

        assert len(all_rows) > len(camp_rows)
        assert all(r["campaign_id"] is not None for r in camp_rows)
        assert all(r["campaign_name"] for r in camp_rows)


@pytest.mark.asyncio
async def test_launch_blocked_when_smtp_unconfigured(monkeypatch):
    """SMTP 설정 미완료 시 캠페인 실행이 400으로 차단된다"""
    from app.core.config import settings
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASS", "")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cid = await _create_campaign(ac, "인사팀", "naver_new_env_login")
        res = await ac.post(f"/api/v1/campaigns/{cid}/launch")
        assert res.status_code == 400
        assert "SMTP" in res.json()["detail"]
