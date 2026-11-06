import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.database import AsyncSessionLocal
from app.models.user import User
from app.models.nfc_card import NfcCard
from app.models.equipment import TrainingEquipment, EquipmentType
from app.models.event_log import EventLog, EventType
from sqlalchemy import select


async def _make_admin(email: str = "nfc_admin@test.local") -> str:
    async with AsyncSessionLocal() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if not user:
            user = User(
                name="NFC 관리자",
                email=email,
                password_hash="test_pw_hash",
                is_admin=True,
            )
            session.add(user)
            await session.commit()
    return email


@pytest.mark.asyncio
async def test_nfc_card_crud():
    """NFC 디지털 명함 생성, 조회, 수정, 삭제 CRUD API 검증"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 생성
        create_payload = {
            "card_title": "테스트 CSO 명함",
            "name": "홍길동",
            "english_name": "Gildong Hong",
            "company": "RansomGuard Tech",
            "department": "보안아키텍처팀",
            "position": "Chief Security Officer",
            "phone": "010-1234-5678",
            "email": "gildong.hong@ransomguard.tech",
            "address": "서울시 강남구 테헤란로 123",
            "bio": "디지털 침해 대응과 사이버 레질리언스 리더",
            "theme_color": "#10b981",
            "custom_links": [
                {"label": "GitHub", "icon": "fa-brands fa-github", "url": "https://github.com/gildong"},
                {"label": "LinkedIn", "icon": "fa-brands fa-linkedin", "url": "https://linkedin.com/in/gildong"}
            ]
        }
        res_create = await ac.post("/api/v1/nfc/cards", json=create_payload)
        assert res_create.status_code == 201
        card = res_create.json()
        card_id = card["id"]
        token = card["device_token"]
        assert card["name"] == "홍길동"
        assert card["english_name"] == "Gildong Hong"
        assert card["company"] == "RansomGuard Tech"
        assert card["theme_color"] == "#10b981"
        assert len(card["custom_links"]) == 2
        assert token.startswith("eq_nfc_")

        # 2. 목록 조회
        res_list = await ac.get("/api/v1/nfc/cards")
        assert res_list.status_code == 200
        cards = res_list.json()
        assert any(c["id"] == card_id for c in cards)

        # 3. ID로 단일 조회
        res_get = await ac.get(f"/api/v1/nfc/cards/{card_id}")
        assert res_get.status_code == 200
        assert res_get.json()["name"] == "홍길동"

        # 4. 토큰으로 조회
        res_by_token = await ac.get(f"/api/v1/nfc/cards/by-token/{token}")
        assert res_by_token.status_code == 200
        assert res_by_token.json()["id"] == card_id

        # 5. 수정
        update_payload = {
            "name": "홍길동 (수정)",
            "position": "보안 최고 책임자",
            "theme_color": "#38bdf8",
            "custom_links": [
                {"label": "Blog", "icon": "fa-solid fa-rss", "url": "https://blog.ransomguard.tech"}
            ]
        }
        res_update = await ac.put(f"/api/v1/nfc/cards/{card_id}", json=update_payload)
        assert res_update.status_code == 200
        updated = res_update.json()
        assert updated["name"] == "홍길동 (수정)"
        assert updated["position"] == "보안 최고 책임자"
        assert updated["theme_color"] == "#38bdf8"
        assert len(updated["custom_links"]) == 1

        # 6. 삭제
        res_delete = await ac.delete(f"/api/v1/nfc/cards/{card_id}")
        assert res_delete.status_code == 204

        # 삭제 후 404 확인
        res_get_deleted = await ac.get(f"/api/v1/nfc/cards/{card_id}")
        assert res_get_deleted.status_code == 404


@pytest.mark.asyncio
async def test_public_card_view_and_nfc_tag_event():
    """NFC 태깅 시 열리는 공개 디지털 명함 뷰(/card/{token}) 및 nfc_tag 이벤트 로깅 검증"""
    token = "eq_nfc_test_view_01"
    async with AsyncSessionLocal() as session:
        card = NfcCard(
            card_title="공개 뷰 테스트 명함",
            device_token=token,
            name="이순신",
            english_name="Soonshin Lee",
            company="해상방위사령부",
            position="통제사",
            phone="010-7777-8888",
            email="admiral.lee@navy.mil",
            address="전라좌수영 본영",
            bio="필사즉생 필생즉사",
            theme_color="#38bdf8",
            custom_links=[
                {"label": "작전본부", "icon": "fa-solid fa-shield", "url": "https://navy.example.com"}
            ]
        )
        session.add(card)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 로그인 쿠키 없이 접근 (외부 스마트폰 태깅 상황)
        res = await ac.get(
            f"/card/{token}",
            headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)", "X-Forwarded-For": "203.0.113.19"}
        )
        assert res.status_code == 200
        html = res.text
        # 명함 내용 확인
        assert "이순신" in html
        assert "Soonshin Lee" in html
        assert "해상방위사령부" in html
        assert "통제사" in html
        assert "010-7777-8888" in html
        assert "작전본부" in html
        # URL 전체는 링크 텍스트에 뜨지 않고 라벨만 떠야 함
        assert 'class="link-chip"' in html

        # nfc_tag 이벤트가 정상 수집되었는지 검증
        async with AsyncSessionLocal() as session:
            ev = (await session.execute(
                select(EventLog).where(EventLog.token == token, EventLog.event_type == EventType.NFC_TAG)
            )).scalar_one_or_none()
            assert ev is not None
            assert ev.ip_address == "203.0.113.19"
            assert "iPhone" in (ev.user_agent or "")


@pytest.mark.asyncio
async def test_vcard_download():
    """스마트폰 주소록 저장용 vCard(.vcf) 파일 다운로드 검증"""
    token = "eq_nfc_test_vcard_01"
    async with AsyncSessionLocal() as session:
        card = NfcCard(
            card_title="vCard 테스트 명함",
            device_token=token,
            name="강감찬",
            company="고려방위국",
            position="상원수",
            phone="010-9999-0000",
            email="kamchan.kang@korea.gov",
            address="개경 중앙청사",
            bio="귀주대첩 승리 주역"
        )
        session.add(card)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/card/{token}/vcard")
        assert res.status_code == 200
        assert "text/vcard" in res.headers["content-type"]
        vcard_text = res.text
        assert "BEGIN:VCARD" in vcard_text
        assert "FN:강감찬" in vcard_text
        assert "ORG:고려방위국;" in vcard_text
        assert "TEL;TYPE=CELL,VOICE:010-9999-0000" in vcard_text
        assert "EMAIL;TYPE=WORK,INTERNET:kamchan.kang@korea.gov" in vcard_text
        assert "END:VCARD" in vcard_text


@pytest.mark.asyncio
async def test_nfc_dashboard_page():
    """대시보드 내 NFC 명함 관리 페이지(/nfc-card) 및 로그 페이지(/nfc-logs) 접근 권한 검증"""
    admin_email = await _make_admin("nfc_gate_admin@test.local")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 미인증 접근 시 /login 리다이렉트
        res_guest_card = await ac.get("/nfc-card", follow_redirects=False)
        assert res_guest_card.status_code in (302, 303)
        assert res_guest_card.headers["location"] == "/login"

        res_guest_logs = await ac.get("/nfc-logs", follow_redirects=False)
        assert res_guest_logs.status_code in (302, 303)
        assert res_guest_logs.headers["location"] == "/login"

        # 관리자 인증
        ac.cookies.set("rg_login", admin_email)

        # 1. /nfc-card: 명함 제작/커스텀 관리 에디터 뷰
        res_card = await ac.get("/nfc-card")
        assert res_card.status_code == 200
        assert "NFC 디지털 명함" in res_card.text
        assert "nfcCardSelector" in res_card.text
        assert "previewStage" in res_card.text

        # 2. /nfc-logs: NFC 태깅 접속 로그 뷰
        res_logs = await ac.get("/nfc-logs")
        assert res_logs.status_code == 200
        assert "NFC 태깅" in res_logs.text
        assert "nfcEventLogTableBody" in res_logs.text

        # 3. /nfc: 기존 경로 접근 시 리다이렉트 또는 접속 가능
        res_redirect = await ac.get("/nfc", follow_redirects=True)
        assert res_redirect.status_code == 200
        assert "nfcEventLogTableBody" in res_redirect.text


@pytest.mark.asyncio
async def test_nfc_landing_page_logging():
    """NFC 태그로 모의 로그인 랜딩 페이지 진입 시 nfc_tag 자동 로깅 및 다중 태깅(중복 허용) 검증"""
    token = "nfc_landing_test_card_01"

    # 1. NFC 장비 및 카드 등록
    async with AsyncSessionLocal() as session:
        eq = TrainingEquipment(
            equipment_name="현관 게이트 태그용 NFC",
            equipment_type=EquipmentType.NFC_CARD,
            device_token=token,
            description="훈련용 NFC 명함 카드",
        )
        session.add(eq)
        await session.flush()

        card = NfcCard(
            equipment_id=eq.id,
            device_token=token,
            card_title="보안팀 대표 명함",
            name="이순신",
            company="해상보안연구소",
            department="사이버작전과",
        )
        session.add(card)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1차 랜딩 페이지 접속 (tracks 파라미터 없이 오직 token만 전달)
        res1 = await ac.get(f"/landing/naver-login?token={token}")
        assert res1.status_code == 200

        # DB에서 nfc_tag 이벤트 확인
        async with AsyncSessionLocal() as session:
            stmt = select(EventLog).where(
                EventLog.token == token,
                EventLog.event_type == EventType.NFC_TAG,
            )
            logs = (await session.execute(stmt)).scalars().all()
            assert len(logs) == 1
            log1 = logs[0]
            assert log1.payload_details.get("equipment_name") == "현관 게이트 태그용 NFC"
            assert log1.payload_details.get("card_name") == "이순신"
            assert log1.payload_details.get("card_company") == "해상보안연구소"

        # 2차 랜딩 페이지 접속 (동일 토큰, 동일 클라이언트 IP -> 중복 제외 없이 매 태깅마다 로깅되어야 함)
        res2 = await ac.get(f"/landing/naver-login?token={token}")
        assert res2.status_code == 200

        async with AsyncSessionLocal() as session:
            stmt = select(EventLog).where(
                EventLog.token == token,
                EventLog.event_type == EventType.NFC_TAG,
            )
            logs = (await session.execute(stmt)).scalars().all()
            assert len(logs) == 2, "NFC 태깅은 토큰/IP 중복 제외 없이 매 태깅마다 기록되어야 합니다."

        # 3. is_nfc=true 쿼리 파라미터 유입 테스트 (토큰 접두사가 nfc가 아니더라도)
        custom_token = "gate_access_token_999"
        res3 = await ac.get(f"/landing/naver-login?token={custom_token}&is_nfc=true")
        assert res3.status_code == 200

        async with AsyncSessionLocal() as session:
            stmt = select(EventLog).where(
                EventLog.token == custom_token,
                EventLog.event_type == EventType.NFC_TAG,
            )
            logs = (await session.execute(stmt)).scalars().all()
            assert len(logs) == 1

