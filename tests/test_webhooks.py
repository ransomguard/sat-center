import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.fixture
def mock_mailtrap_sdk(monkeypatch):
    """실제 Mailtrap 발송을 차단하고 SDK 발송 결과를 고정"""
    state = {"sent": True}

    def fake_send(to_email, target_name, subject, html_body, custom_variables=None):
        if state["sent"]:
            return {"sent": True, "method": "mailtrap_sdk", "to": to_email, "message": "mocked"}
        return {"sent": False, "method": "mailtrap_sdk", "error": "mocked failure", "message": "mocked failure"}

    monkeypatch.setattr("app.core.mailer._send_mailtrap_sdk_sync", fake_send)
    return state


async def _send_real_email(ac, user_id: int = 2) -> str:
    res = await ac.post("/api/v1/emails/phishing/send", json={"user_id": user_id, "is_simulation": False})
    assert res.status_code == 200
    return res.json()["email_token"]


async def _dispatch_status(ac, email_token: str) -> str:
    dispatches = (await ac.get("/api/v1/emails/dispatches")).json()
    return {d["email_token"]: d["status"] for d in dispatches}[email_token]


@pytest.mark.asyncio
async def test_email_send_saves_dispatch(mock_mailtrap_sdk):
    """실제 메일 발송 시점에 email_token이 EmailDispatch로 저장되고, SDK 발송 실패 시 failed로 기록"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        token = await _send_real_email(ac)
        assert await _dispatch_status(ac, token) == "sent"

        mock_mailtrap_sdk["sent"] = False
        failed_token = await _send_real_email(ac)
        assert await _dispatch_status(ac, failed_token) == "failed"


@pytest.mark.asyncio
async def test_mailtrap_webhook_delivery(mock_mailtrap_sdk):
    """Mailtrap delivery 웹훅은 발송 시 저장된 EmailDispatch 상태만 delivered로 갱신"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        token = await _send_real_email(ac)

        res = await ac.post("/api/v1/webhooks/mailtrap", json=_mailtrap_event("delivery", "evt_del_001", token))
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "success"
        assert data["processed_count"] == 1
        assert data["results"][0]["status"] == "delivered"
        assert await _dispatch_status(ac, token) == "delivered"

        # 발송 이력이 없는 토큰의 웹훅은 새 레코드를 만들지 않음
        res = await ac.post("/api/v1/webhooks/mailtrap", json=_mailtrap_event("delivery", "evt_del_002", "emt_unknown_token"))
        assert res.json()["results"][0]["status"] == "dispatch_not_found"
        tokens = [d["email_token"] for d in (await ac.get("/api/v1/emails/dispatches")).json()]
        assert "emt_unknown_token" not in tokens


@pytest.mark.asyncio
async def test_mailtrap_webhook_open_deduction():
    """Mailtrap open 웹훅 수신 시 EMAIL_OPEN 이벤트 로깅 및 사용자 점수 -10점 감점 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        payload = {
            "event": "open",
            "custom_variables": {
                "email_token": "emt_test_open_001",
                "user_id": "1",
                "target_name": "김보안 (관리자)",
                "template_id": "security_notice"
            },
            "email": "admin.kim@company.com",
            "event_id": "evt_open_001"
        }

        res = await ac.post("/api/v1/webhooks/mailtrap", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["results"][0]["score_delta"] == -10
        assert data["results"][0]["new_score"] == 90

        # User 1 조회 시 security_score 확인
        u_res = await ac.get("/api/v1/users/1")
        assert u_res.status_code == 200
        assert u_res.json()["security_score"] == 90


@pytest.mark.asyncio
async def test_mailtrap_webhook_click_ignored():
    """click 웹훅은 랜딩 페이지가 처리하므로 웹훅에서는 기록/감점하지 않는다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        payload = {
            "event": "click",
            "custom_variables": {"email_token": "emt_test_click_001", "user_id": "2"},
            "email": "gildong.hong@company.com"
        }

        before = (await ac.get("/api/v1/users/2")).json()["security_score"]
        res = await ac.post("/api/v1/webhooks/mailtrap", json=payload)
        assert res.status_code == 200
        result = res.json()["results"][0]
        assert result["status"] == "ignored_click_handled_by_landing"
        assert "score_delta" not in result
        assert (await ac.get("/api/v1/users/2")).json()["security_score"] == before


@pytest.mark.asyncio
async def test_mailtrap_webhook_spam_report():
    """Mailtrap spam_complaint 웹훅 수신 시 SPAM_COMPLAINT 이벤트 로깅 및 사용자 점수 +20점 가점 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        payload = {
            "event": "spam_complaint",
            "custom_variables": {
                "email_token": "emt_test_spam_001",
                "user_id": "3",
                "target_name": "이영희"
            },
            "email": "younghee.lee@company.com"
        }

        before = (await ac.get("/api/v1/users/3")).json()["security_score"]
        res = await ac.post("/api/v1/webhooks/mailtrap", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["results"][0]["score_delta"] == 20

        u_res = await ac.get("/api/v1/users/3")
        assert u_res.status_code == 200
        assert u_res.json()["security_score"] == before + 20



def _mailtrap_event(event: str, event_id: str, email_token: str, **extra):
    """Mailtrap 공식 웹훅 페이로드 구조"""
    return {
        "event": event,
        "category": "[보안공지] 계정 점검",
        "custom_variables": {"email_token": email_token, "template_id": "security_notice"},
        "message_id": f"msg_{event_id}",
        "email": "gildong.hong@company.com",
        "event_id": event_id,
        "timestamp": 1733497282,
        "sending_domain_name": "examplesender.com",
        "sending_stream": None,
        **extra,
    }


@pytest.mark.asyncio
async def test_mailtrap_webhook_batch_failure_statuses(mock_mailtrap_sdk):
    """{"events": [...]} 배치 포맷: bounce/reject/suspension은 failed, soft bounce는 상태 유지"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        sb, b, r, su = [await _send_real_email(ac) for _ in range(4)]

        body = {"events": [
            _mailtrap_event("soft bounce", "evt_sb_001", sb, response="4.7.1 Temporary error, please retry", response_code=451, bounce_category="greylisting"),
            _mailtrap_event("bounce", "evt_b_001", b, response="5.5.1 User Unknown", response_code=550, bounce_category="badrecipient"),
            _mailtrap_event("reject", "evt_r_001", r, reason="Recipient in suppression list. Reason: unsubscription"),
            _mailtrap_event("suspension", "evt_s_001", su, reason="Domain not verified"),
        ]}
        res = await ac.post("/api/v1/webhooks/mailtrap", json=body)
        assert res.status_code == 200
        results = res.json()["results"]
        assert [x["status"] for x in results] == ["sent", "failed", "failed", "failed"]
        assert results[1]["response_code"] == 550
        assert results[2]["reason"].startswith("Recipient in suppression list")

        assert await _dispatch_status(ac, sb) == "sent"
        assert await _dispatch_status(ac, b) == "failed"
        assert await _dispatch_status(ac, r) == "failed"
        assert await _dispatch_status(ac, su) == "failed"

        # soft bounce 재시도 후 delivery 수신 시 delivered, 실패 확정 건은 delivery로 덮어쓰지 않음
        await ac.post("/api/v1/webhooks/mailtrap", json=_mailtrap_event("delivery", "evt_d_002", sb))
        await ac.post("/api/v1/webhooks/mailtrap", json=_mailtrap_event("delivery", "evt_d_003", b))
        assert await _dispatch_status(ac, sb) == "delivered"
        assert await _dispatch_status(ac, b) == "failed"


@pytest.mark.asyncio
async def test_mailtrap_webhook_open_keeps_earliest_time():
    """open 웹훅은 email_token별 1건만 유지하며, 더 이른 시각이 오면 개봉 시각을 갱신한다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        before = (await ac.get("/api/v1/users/2")).json()["security_score"]

        # 1) 최초 개봉(늦은 시각) -> 기록 + 감점
        r1 = (await ac.post("/api/v1/webhooks/mailtrap",
              json=_mailtrap_event("open", "evt_o1", "emt_open_time", timestamp=1733497400))).json()["results"][0]
        assert r1["status"] == "recorded"
        assert r1["score_delta"] == -10
        assert (await ac.get("/api/v1/users/2")).json()["security_score"] == max(0, before - 10)

        # 2) 더 이른 시각 -> 시각만 갱신, 추가 감점 없음
        r2 = (await ac.post("/api/v1/webhooks/mailtrap",
              json=_mailtrap_event("open", "evt_o2", "emt_open_time", timestamp=1733497000))).json()["results"][0]
        assert r2["status"] == "open_time_updated"
        assert (await ac.get("/api/v1/users/2")).json()["security_score"] == max(0, before - 10)

        # 3) 더 늦은 시각 -> 무시
        r3 = (await ac.post("/api/v1/webhooks/mailtrap",
              json=_mailtrap_event("open", "evt_o3", "emt_open_time", timestamp=1733499999))).json()["results"][0]
        assert r3["status"] == "duplicate_ignored"

        # EMAIL_OPEN 행은 1건만 존재하고, 보존된 시각은 가장 이른 값
        events = (await ac.get("/api/v1/stats/events", params={"is_simulation": "false", "limit": 200})).json()
        opens = [e for e in events if e["event_type"] == "email_open" and e["token"] == "emt_open_time"]
        assert len(opens) == 1
        assert opens[0]["timestamp"].startswith("2024-12-06T14:56:40")  # 1733497000 UTC


@pytest.mark.asyncio
async def test_mailtrap_webhook_spam_and_unsubscribe():
    """실제 이벤트명 'spam' 가점 처리 및 'unsubscribe' 기록(점수 변동 없음)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        before = (await ac.get("/api/v1/users/2")).json()["security_score"]
        spam = (await ac.post("/api/v1/webhooks/mailtrap", json=_mailtrap_event("spam", "evt_spam_002", "emt_spam_002"))).json()["results"][0]
        assert spam["score_delta"] == 20
        assert spam["new_score"] == before + 20

        unsub = (await ac.post("/api/v1/webhooks/mailtrap", json=_mailtrap_event("unsubscribe", "evt_unsub_001", "emt_unsub_001"))).json()["results"][0]
        assert unsub["status"] == "recorded"
        assert "score_delta" not in unsub
        assert (await ac.get("/api/v1/users/2")).json()["security_score"] == spam["new_score"]


@pytest.mark.asyncio
async def test_mailtrap_webhook_simulation_not_scored():
    """custom_variables.is_simulation=true 이벤트는 시뮬레이션으로 분리되고 점수에 반영되지 않음"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")

        before = (await ac.get("/api/v1/users/2")).json()["security_score"]
        evt = _mailtrap_event("open", "evt_sim_open_001", "emt_sim_open")
        evt["custom_variables"]["is_simulation"] = "true"
        result = (await ac.post("/api/v1/webhooks/mailtrap", json=evt)).json()["results"][0]
        assert result["status"] == "recorded"
        assert "score_delta" not in result
        assert (await ac.get("/api/v1/users/2")).json()["security_score"] == before


@pytest.mark.asyncio
async def test_mailtrap_webhook_ndjson_body():
    """Mailtrap이 보내는 NDJSON(줄바꿈 구분 다중 JSON) 본문을 정상 파싱한다"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/users/seed")
        ndjson = (
            '{"event":"delivery","custom_variables":{"email_token":"emt_nd_1"},"email":"a@x.com","event_id":"nd1","timestamp":1733497282}\n'
            '{"event":"open","custom_variables":{"email_token":"emt_nd_2"},"email":"b@x.com","event_id":"nd2","timestamp":1733497341}\n'
        )
        res = await ac.post("/api/v1/webhooks/mailtrap", content=ndjson,
                            headers={"Content-Type": "application/json"})
        assert res.status_code == 200
        data = res.json()
        assert data["processed_count"] == 2
        assert [r["event"] for r in data["results"]] == ["delivery", "open"]
