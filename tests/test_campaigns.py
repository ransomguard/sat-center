import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_campaign_crud_flow():
    """보안 훈련 캠페인 생성, 목록 조회, 상태 변경, 삭제 통합 테스트"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Campaign 생성
        create_res = await ac.post("/api/v1/campaigns/", json={
            "name": "2026년 2분기 사내 보안 교육 훈련",
            "description": "보안 인식 고취 훈련 프로젝트",
            "target_department": "정보보안팀",
            "template_code": "campaign_annual_training"
        })
        assert create_res.status_code == 201
        campaign = create_res.json()
        campaign_id = campaign["id"]
        assert campaign["name"] == "2026년 2분기 사내 보안 교육 훈련"
        assert campaign["target_department"] == "정보보안팀"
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
