from fastapi import APIRouter
from . import root, phishing


router = APIRouter(prefix="/emails")


router.include_router(root.router)
router.include_router(phishing.router)
