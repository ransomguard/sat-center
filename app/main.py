from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pathlib import Path
import os

from app.core.config import settings
from app.core.database import init_db, get_db
from app.core.security import mask_email
from app.api.v1.router import api_v1_router
from app.core.mailer import DEFAULT_TEMPLATE_ID, get_available_templates, is_mailtrap_configured
from app.core.security import get_client_ip
from app.core.landing import landing_page_slugs, landing_page_labels
from app.core.posters import POSTERS, poster_options
from app.models.user import User, Department
from app.services.landing_service import record_landing_click, record_result_view_events


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: 데이터베이스 테이블 자동 초기화 및 시드 로딩
    await init_db()
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/swagger",   # Swagger UI
    redoc_url="/redoc",
    lifespan=lifespan
)

# Jinja2 Templates 마운트
templates_dir = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=templates_dir)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static Files 마운트
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

# API v1 Router 연결
app.include_router(api_v1_router, prefix=settings.API_V1_STR)


@app.get("/", include_in_schema=False)
async def root():
    """루트 접속 시 대시보드로 자동 리다이렉트 (API 문서에서 숨김)"""
    return RedirectResponse(url="/dashboard")


async def _render_page(
    request: Request,
    template_name: str,
    active_tab: str,
    page_title: str,
    page_desc: str,
    db: AsyncSession
):
    users_res = await db.execute(select(User).order_by(User.id))
    users = users_res.scalars().all()

    depts_res = await db.execute(select(Department).order_by(Department.name))
    departments = depts_res.scalars().all()

    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context={
            "active_tab": active_tab,
            "page_title": page_title,
            "page_desc": page_desc,
            "users": users,
            "departments": departments,
            "mailtrap_configured": is_mailtrap_configured(),
            "email_templates": get_available_templates(),
            "default_template_id": DEFAULT_TEMPLATE_ID,
            "landing_pages": landing_page_labels(),
            "posters": poster_options(),
            "base_url": settings.BASE_URL,
        }
    )


@app.get("/dashboard", include_in_schema=False)
async def get_dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    """종합 현황 대시보드 뷰"""
    return await _render_page(
        request=request,
        template_name="dashboard.html",
        active_tab="overview",
        page_title="보안 인식 훈련 센터 대시보드",
        page_desc="사내 직원 훈련용 이메일, 폼 제출 및 최상위 훈련 장비(러버더키 등) 모니터링",
        db=db
    )


@app.get("/users", include_in_schema=False)
async def get_users_page(request: Request, db: AsyncSession = Depends(get_db)):
    """사용자 및 개인/업무용 기기 관리 뷰"""
    return await _render_page(
        request=request,
        template_name="users.html",
        active_tab="users",
        page_title="사용자 및 개인/업무용 기기 관리",
        page_desc="사용자별 PC, 모바일, 태블릿 등 개인 기기 1:N 연결",
        db=db
    )


@app.get("/equipments", include_in_schema=False)
async def get_equipments_page(request: Request, db: AsyncSession = Depends(get_db)):
    """최상위 훈련 전용 장비 관리 뷰"""
    return await _render_page(
        request=request,
        template_name="equipments.html",
        active_tab="equipments",
        page_title="최상위 훈련 전용 장비 관리",
        page_desc="사용자 종속 없이 센터 전체에서 최상위 공유 관리되는 훈련 장비 (러버더키, USB 드롭 등)",
        db=db
    )


# --- 훈련(Simulations) 그룹: 캠페인 관리 + 단건 테스트 ---

@app.get("/campaigns", include_in_schema=False)
async def get_campaigns_page(request: Request, db: AsyncSession = Depends(get_db)):
    """캠페인 관리 뷰 (훈련 작전 생성/실행/통계)"""
    return await _render_page(
        request=request,
        template_name="campaigns.html",
        active_tab="campaigns_list",
        page_title="캠페인 관리",
        page_desc="훈련용 이메일 템플릿과 대상 그룹을 묶어 훈련 캠페인을 생성·실행하고 감염률 통계를 확인합니다.",
        db=db
    )


@app.get("/campaigns/sent", include_in_schema=False)
async def get_campaign_dispatches_page(request: Request, db: AsyncSession = Depends(get_db)):
    """캠페인 발송 메일 목록 뷰 (campaign_id가 있는 발송 건만)"""
    return await _render_page(
        request=request,
        template_name="campaign_dispatches.html",
        active_tab="campaigns_sent",
        page_title="캠페인 발송 메일 목록",
        page_desc="훈련 캠페인 실행으로 임직원에게 발송된 훈련용 이메일 전송 결과 및 고유 토큰을 조회합니다.",
        db=db
    )


@app.get("/emails/preview", include_in_schema=False)
async def get_email_preview_page(request: Request, db: AsyncSession = Depends(get_db)):
    """훈련용 이메일 템플릿 미리보기 뷰 - 실제 발송 없이 템플릿을 수신자 정보에 맞춰 미리 확인"""
    return await _render_page(
        request=request,
        template_name="email_preview.html",
        active_tab="email_preview",
        page_title="훈련용 이메일 템플릿 미리보기",
        page_desc="훈련용 이메일 템플릿을 수신자 성명·제목에 맞춰 실시간으로 미리 확인합니다. (실제 발송 없음)",
        db=db
    )



@app.get("/simulator", include_in_schema=False)
async def get_simulator_page(request: Request, db: AsyncSession = Depends(get_db)):
    """위험 행위 비콘 시뮬레이터 (Playground) 뷰"""
    return await _render_page(
        request=request,
        template_name="simulator.html",
        active_tab="simulator",
        page_title="위험 행위 비콘 시뮬레이터 (Playground)",
        page_desc="버튼 클릭으로 수집 백엔드 API 라이브 시험 전송 (실제 사내 훈련 데이터와 100% 분리 수집됨)",
        db=db
    )


@app.get("/qr", include_in_schema=False)
async def get_qr_page(request: Request, db: AsyncSession = Depends(get_db)):
    """QR 코드 생성 뷰 - 랜딩 페이지를 선택하면 QR 전용 토큰이 포함된 접속 URL의 QR 코드를 생성"""
    return await _render_page(
        request=request,
        template_name="qr.html",
        active_tab="qr",
        page_title="QR 코드 생성",
        page_desc="모의 로그인 랜딩 페이지를 선택해 QR 전용 토큰이 포함된 접속 URL의 QR 코드를 생성합니다.",
        db=db
    )


@app.get("/usb", include_in_schema=False)
async def get_usb_page(request: Request, db: AsyncSession = Depends(get_db)):
    """USB 드롭 훈련용 단일 HTML 템플릿 미리보기/다운로드 뷰"""
    return await _render_page(
        request=request,
        template_name="usb_preview.html",
        active_tab="usb",
        page_title="USB 드롭 템플릿",
        page_desc="습득한 USB의 HTML 파일을 미리보고, 센터 주소·장비 토큰을 주입한 완성본 HTML을 다운로드합니다.",
        db=db
    )


def _safe_qr_file(name: str):
    """QR_STORAGE_DIR 내부의 안전한 파일 경로를 반환(경로 탈출 차단). 유효하지 않으면 None."""
    storage = Path(settings.QR_STORAGE_DIR).resolve()
    candidate = (storage / name).resolve()
    if storage not in candidate.parents or not candidate.is_file():
        return None
    return candidate


@app.get("/qr-files/{name}", include_in_schema=False)
async def get_qr_file(name: str):
    """관리자가 직접 올린 QR 이미지(QR_STORAGE_DIR) 서빙 (포스터 <img> 및 미리보기용)"""
    path = _safe_qr_file(name)
    if not path:
        raise HTTPException(status_code=404)
    return FileResponse(path)


@app.get("/poster/{slug}", include_in_schema=False)
async def get_poster(request: Request, slug: str, page: str = "", token: str = "", qr: str = ""):
    """
    QR 홍보 포스터 뷰. QR 소스는 둘 중 하나:
    - 랜딩 모드: page(+token)로 만든 접속 URL을 qrcode.js로 즉시 생성
    - 저장 QR 모드: 서버에 올린 QR 이미지(qr=<파일명>)를 그대로 삽입
    """
    if slug not in POSTERS:
        raise HTTPException(status_code=404)

    qr_img = ""
    url = ""
    if qr:
        if not _safe_qr_file(qr):
            raise HTTPException(status_code=404)
        qr_img = f"/qr-files/{qr}"
    elif page and token:
        base_url = settings.BASE_URL.rstrip("/")
        url = f"{base_url}/landing/{page}?tracks=qr_scan&token={token}"

    return templates.TemplateResponse(
        request=request,
        name=f"posters/{slug}.html",
        context={"url": url, "qr_img": qr_img, "page": page, "token": token, "poster": slug},
    )


async def _render_email_landing(request: Request, token: str = "", db: AsyncSession = Depends(get_db)):
    """훈련용 이메일 내 링크 클릭 시 노출되는 모의 로그인 랜딩 페이지 (email_token 기반 사용자 탐지/감점)"""
    if not token:
        raise HTTPException(status_code=404)

    template_id = request.url.path.split("/")[2].replace("-", "_")  # URL 경로에서 템플릿 ID 추출 (예: naver-login -> naver_login)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    user_info = await record_landing_click(db, token, client_ip, user_agent, template_id)

    masked_email = mask_email(user_info["target_email"]) if user_info["target_email"] else None

    return templates.TemplateResponse(
        request=request,
        name=f"landing/{template_id}.html",
        context={
            **user_info,
            "token": token,
            "base_url": settings.BASE_URL.rstrip("/"),
            "api_base": settings.API_V1_STR,
            "target_masked_email": masked_email,
        },
    )


for _landing_slug in landing_page_slugs():
    app.add_api_route(f"/landing/{_landing_slug}", _render_email_landing, methods=["GET"], include_in_schema=False)
    app.add_api_route(f"/landing/{_landing_slug}/", _render_email_landing, methods=["GET"], include_in_schema=False)

track_actions = {
    "mail_open": "이메일 오픈",
    "mail_click": "메일 내 링크 클릭",
    "qr_scan": "QR 코드 스캔",
    "form_submit": "계정 정보 입력",
}

@app.get("/result-view", response_class=HTMLResponse, include_in_schema=False)
async def get_scalar_api_docs(request: Request, email_token: str = "", tracks: str = "", db: AsyncSession = Depends(get_db)):
    """최종 결과 페이지 (API 문서에서 숨김)"""

    track_list = [action.strip() for action in (tracks.split(",") if tracks else []) if action.strip()]
    actions = [track_actions[action] for action in track_list if action in track_actions]

    context = {
        "actions": actions,
    }

    if email_token:
        # 메일 링크가 landing을 거치지 않고 바로 /result-view로 접근하는 경우 처리.
        # tracks에 명시된 이전 과정(개봉/클릭/제출) 중 아직 기록되지 않은 이벤트를 해당 사용자로 멱등 기록한다.
        client_ip = get_client_ip(request)
        user_agent = request.headers.get("user-agent")
        await record_result_view_events(db, email_token, track_list, client_ip, user_agent)

    return templates.TemplateResponse(
        request=request,
        name="result_view.html",
        context=context
    )


@app.get("/scalar", response_class=HTMLResponse, include_in_schema=False)
async def get_scalar_api_docs():
    """Scalar 기반 모던 API 문서 reference 엔드포인트 (API 문서에서 숨김)"""
    scalar_html = f"""
    <!doctype html>
    <html>
      <head>
        <title>{settings.PROJECT_NAME} - Scalar API Reference</title>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <style>
          body {{
            margin: 0;
            padding: 0;
          }}
        </style>
      </head>
      <body>
        <script
          id="api-reference"
          data-url="{settings.API_V1_STR}/openapi.json"
          data-proxy-url="https://proxy.scalar.com">
        </script>
        <script src="https://cdn.jsdelivr.net/npm/@scalar/api-reference"></script>
      </body>
    </html>
    """
    return HTMLResponse(content=scalar_html)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
