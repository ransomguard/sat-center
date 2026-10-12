import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_user_creation_and_device_registration_with_network_info():
    """사용자 순수 등록 및 개인기기 연결 (MAC 주소, 시리얼 번호, IPv4, IPv6) API 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. 사용자 순수 신규 등록 (사용자 폼에는 네트워크 정보 미포함)
        user_res = await ac.post("/api/v1/users/", json={
            "name": "네트워크 테스트 사용자",
            "email": "net.test@company.com",
            "position": "네트워크 엔지니어",
            "department_name": "정보보안팀"
        })
        assert user_res.status_code == 201
        user_data = user_res.json()
        user_id = user_data["id"]

        # 2. 사용자 상세 조회 (등록 초기에는 기기 없음)
        detail_res = await ac.get(f"/api/v1/users/{user_id}")
        assert detail_res.status_code == 200
        detail_data = detail_res.json()
        assert len(detail_data["devices"]) == 0

        # 3. 개인 기기 연결 등록 (MAC 주소, 시리얼 번호, IPv4, IPv6 포함)
        dev_res = await ac.post(f"/api/v1/users/{user_id}/devices", json={
            "device_name": "테스트 업무용 랩탑",
            "device_type": "laptop",
            "os_info": "macOS Sequoia",
            "mac_address": "00:11:22:33:44:55",
            "serial_number": "SN-MAC-LAPTOP-99",
            "ipv4_address": "10.0.0.123",
            "ipv6_address": "2001:db8::1"
        })
        assert dev_res.status_code == 201
        dev_data = dev_res.json()
        assert dev_data["mac_address"] == "00:11:22:33:44:55"
        assert dev_data["serial_number"] == "SN-MAC-LAPTOP-99"
        assert dev_data["ipv4_address"] == "10.0.0.123"
        assert dev_data["ipv6_address"] == "2001:db8::1"

        # 4. 기기 전체 목록 재확인
        dev_list_res = await ac.get(f"/api/v1/users/{user_id}/devices")
        assert dev_list_res.status_code == 200
        dev_list = dev_list_res.json()
        assert len(dev_list) == 1


@pytest.mark.asyncio
async def test_user_update_all_fields():
    """사용자 정보 수정: 이름/이메일/직급/부서명/관리자 권한이 모두 PATCH로 반영된다."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = (await ac.post("/api/v1/users/", json={
            "name": "수정전", "email": "before.update@company.com",
            "position": "사원", "department_name": "영업팀", "is_admin": False,
        })).json()
        uid = created["id"]
        assert created["is_admin"] is False

        # 모든 필드 변경 (관리자 권한 부여 포함)
        patched = await ac.patch(f"/api/v1/users/{uid}", json={
            "name": "수정후", "email": "after.update@company.com",
            "position": "팀장", "department_name": "보안관제팀", "is_admin": True,
        })
        assert patched.status_code == 200
        body = patched.json()
        assert body["name"] == "수정후"
        assert body["email"] == "after.update@company.com"
        assert body["position"] == "팀장"
        assert body["is_admin"] is True
        # 부서명 → department_id 반영 확인 (새 부서가 생성/연결되어 null이 아니어야 함)
        detail = (await ac.get(f"/api/v1/users/{uid}")).json()
        assert detail["department_id"] is not None
        assert detail["department_id"] == body["department_id"]

        # 관리자 권한 해제도 가능해야 한다 (False 명시 전송)
        unset = await ac.patch(f"/api/v1/users/{uid}", json={"is_admin": False})
        assert unset.status_code == 200
        assert unset.json()["is_admin"] is False


@pytest.mark.asyncio
async def test_admin_set_password_clears_temp_password():
    """관리자가 비밀번호를 직접 설정하면 temp_password가 해제(None)되어 최초 로그인 변경이 불필요해진다."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = (await ac.post("/api/v1/users/", json={
            "name": "비번설정대상", "email": "setpw.target@company.com",
        })).json()
        uid = created["id"]
        # 신규 생성 시엔 임시 비밀번호 상태
        assert created["temp_password"] is not None

        # 짧은 비밀번호는 거부(8자 미만)
        too_short = await ac.post(f"/api/v1/users/{uid}/set-password", json={"password": "1234"})
        assert too_short.status_code == 422

        # 직접 설정 → temp_password 해제(= 영구 비밀번호, 최초 로그인 변경 불필요)
        r = await ac.post(f"/api/v1/users/{uid}/set-password", json={"password": "MyOwnPass123!"})
        assert r.status_code == 200
        assert r.json()["temp_password"] is None

        # 상세 조회로도 temp_password가 비어 있어야 한다
        detail = (await ac.get(f"/api/v1/users/{uid}")).json()
        assert detail["temp_password"] is None
