from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response
from urllib.parse import quote

from app.core.config import settings
from app.core.usb import render_usb_template, sanitize_download_filename, title_from_filename

router = APIRouter(prefix="/usb", tags=["USB Drop Templates"])

# 토큰 미지정 시 미리보기용 기본 플레이스홀더
_DEFAULT_TOKEN = "USB-DROP-TOKEN-여기에-장비토큰-입력"


@router.get("/preview", response_class=HTMLResponse)
async def preview_usb_template(filename: str = "", token: str = ""):
    """
    USB 템플릿 미리보기 HTML. 센터 주소(BASE_URL)/토큰 주입, 제목은 파일명에서 유도.
    (iframe 미리보기 전용 — 비콘 비활성으로 실제 이벤트 미수집)
    """
    html = render_usb_template(
        base_url=settings.BASE_URL,
        token=token or _DEFAULT_TOKEN,
        title=title_from_filename(filename),
        beacon_enabled=False,
    )
    return HTMLResponse(content=html, status_code=200)


@router.get("/download")
async def download_usb_template(filename: str = "", token: str = ""):
    """
    완성본 단일 HTML 다운로드 (Content-Disposition: attachment).
    센터 주소는 BASE_URL, 토큰은 선택한 USB 드롭 장비의 device_token, 저장 파일명은 사용자가 지정.
    """
    safe_name = sanitize_download_filename(filename)
    html = render_usb_template(
        base_url=settings.BASE_URL,
        token=token or _DEFAULT_TOKEN,
        title=title_from_filename(safe_name),
        beacon_enabled=True,
    )
    disposition = f"attachment; filename=\"usb_template.html\"; filename*=UTF-8''{quote(safe_name)}"
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": disposition},
    )
