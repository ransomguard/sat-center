import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.fixture
def mock_smtp(monkeypatch):
    """실제 SMTP 발송을 차단"""
    def fake_send(to_email, target_name, subject, html_body):
        return {"sent": True, "method": "smtp", "to": to_email, "message": "mocked"}
    monkeypatch.setattr("app.core.mailer._send_smtp_sync", fake_send)


async def _send(ac, user_id: int) -> str:
    res = await ac.post("/api/v1/emails/send", json={"user_id": user_id, "is_simulation": False})
    assert res.status_code == 200
    return res.json()["email_token"]


async def _score(ac, user_id: int) -> int:
    return (await ac.get(f"/api/v1/users/{user_id}")).json()["security_score"]


@pytest.mark.asyncio
async def test_seed_scores_reflect_events():
    """시드된 훈련 이벤트가 사용자별 보안 점수에 반영된다 (기본 100에서 감점)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        # 관리자(이벤트 없음)는 기본 점수 유지
        assert await _score(ac, 1) == 0  # 관리자(이벤트 없음) = 중립 0
        # 홍길동: 개봉(-10) + 클릭(-25) = -35
        assert await _score(ac, 2) == -35
        # 이영희: 개봉(-10) + 클릭(-25) + 폼제출(-50) = -85
        assert await _score(ac, 3) == -85


@pytest.mark.asyncio
async def test_landing_page_renders_and_scores_click(mock_smtp):
    """피싱 이메일 링크 랜딩 페이지가 로그인 폼을 렌더링하고, 진입(클릭) 시 사용자가 감점된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        token = await _send(ac, 7)  # 정우성 (시드 이벤트 없음 -> 100)
        before = await _score(ac, 7)

        res = await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")
        assert res.status_code == 200
        assert "frmNIDLogin" in res.text  # 클론 로그인 폼
        assert token in res.text  # 폼 전송용 토큰이 페이지에 포함

        # 랜딩 접속은 클릭(-25) + 개봉 기록(-10)이 함께 반영됨
        assert await _score(ac, 7) == before - 35


@pytest.mark.asyncio
async def test_landing_click_is_idempotent_per_token(mock_smtp):
    """동일 email_token으로 랜딩 페이지를 여러 번 열어도 클릭·개봉 감점은 각 1회만 적용된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        token = await _send(ac, 7)
        before = await _score(ac, 7)

        for _ in range(3):
            await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")

        # 클릭(-25) + 개봉(-10) 각각 1회만
        assert await _score(ac, 7) == before - 35


@pytest.mark.asyncio
async def test_landing_form_submit_masks_password_and_scores(mock_smtp):
    """랜딩 로그인 폼 제출 시 비밀번호가 마스킹 저장되고, 토큰으로 사용자가 탐지되어 감점된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        token = await _send(ac, 7)
        before = await _score(ac, 7)

        res = await ac.post("/api/v1/track/submit", json={
            "token": token,
            "is_simulation": False,
            "submitted_email_or_id": "woosung.jung@company.com",
            "submitted_password": "SuperSecret123!",
        })
        assert res.status_code == 200
        assert res.json()["status"] == "recorded"

        assert await _score(ac, 7) == before - 50  # 폼 제출 감점

        events = (await ac.get("/api/v1/stats/events", params={"is_simulation": "false", "limit": 200})).json()
        fs = [e for e in events if e["event_type"] == "form_submit" and e["token"] == token][0]
        assert "SuperSecret123!" not in str(fs["payload_details"])
        assert "masked_password" not in (fs["payload_details"] or {})

        submit_logs = (await ac.get("/api/v1/track/submit-logs", params={"token": token})).json()
        assert len(submit_logs) == 1
        assert submit_logs[0]["submitted_email_or_id"] == "woosung.jung@company.com"
        masked = submit_logs[0]["masked_password"]
        assert masked == "Su" + "*" * (len("SuperSecret123!") - 2)
        assert "SuperSecret123!" not in str(submit_logs[0])


@pytest.mark.asyncio
async def test_form_submit_idempotent_per_token(mock_smtp):
    """동일 email_token으로 폼을 여러 번 제출해도 감점은 1회만 적용된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        token = await _send(ac, 7)
        before = await _score(ac, 7)

        for _ in range(3):
            await ac.post("/api/v1/track/submit", json={
                "token": token, "is_simulation": False, "submitted_password": "pw12345",
            })

        assert await _score(ac, 7) == before - 50


@pytest.mark.asyncio
async def test_landing_unregistered_token_not_scored(mock_smtp):
    """등록되지 않은 토큰으로 랜딩 진입 시 이벤트 기록 및 감점에서 제외된다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        before = await _score(ac, 7)

        res = await ac.get("/landing/naver-login?token=emt_does_not_exist")
        assert res.status_code == 200  # 페이지는 노출되나

        assert await _score(ac, 7) == before  # 감점 없음


@pytest.mark.asyncio
async def test_simulation_form_submit_not_scored(mock_smtp):
    """시뮬레이터 폼 제출(is_simulation=true)은 실제 사용자 점수에 반영되지 않는다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        token = await _send(ac, 7)
        # 먼저 실제 클릭 1회로 상태를 만든 뒤
        await ac.get(f"/landing/naver-login?tracks=email_open,link_click&token={token}")
        baseline = await _score(ac, 7)

        # 시뮬레이션 폼 제출은 점수에 영향 없음
        await ac.post("/api/v1/track/submit", json={
            "token": token, "is_simulation": True, "submitted_password": "pw12345",
        })
        assert await _score(ac, 7) == baseline
