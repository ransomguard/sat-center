from fastapi import APIRouter
from app.api.v1 import users, devices, equipments, tracking, campaigns, stats, emails, webhooks, qr, usb

api_v1_router = APIRouter()

# 순서: API Statistics & Dashboard -> webhooks -> users -> devices -> equipments -> tracking -> campaigns -> emails
api_v1_router.include_router(stats.router)
api_v1_router.include_router(webhooks.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(devices.router)
api_v1_router.include_router(equipments.router)
api_v1_router.include_router(tracking.router)
api_v1_router.include_router(campaigns.router)
api_v1_router.include_router(emails.router)
api_v1_router.include_router(qr.router)
api_v1_router.include_router(usb.router)

