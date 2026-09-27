from fastapi import APIRouter
from app.api.v1 import users, devices, equipments, tracking, campaigns, stats

api_v1_router = APIRouter()

# 순서: API Statistics & Dashboard -> users -> devices -> equipments -> tracking -> campaigns
api_v1_router.include_router(stats.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(devices.router)
api_v1_router.include_router(equipments.router)
api_v1_router.include_router(tracking.router)
api_v1_router.include_router(campaigns.router)
