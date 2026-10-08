from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import os

from app.core.config import settings
from app.core.database import init_db, get_db
from app.api.v1.router import api_v1_router
from app.core.mailer import get_available_templates, is_mailtrap_configured
from app.models.user import User, Department
from app.services.landing_service import record_landing_click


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
            "phishing_templates": get_available_templates(template_type="phishing"),
            "email_templates": get_available_templates(template_type="phishing"),
            "all_templates": get_available_templates()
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
        page_desc="사내 직원 훈련용 피싱 메일, 폼 제출 및 최상위 훈련 장비(러버더키 등) 모니터링",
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


# --- 피싱 훈련(Simulations) 그룹: 캠페인 관리 + 단건 테스트 ---

@app.get("/campaigns", include_in_schema=False)
async def get_campaigns_page(request: Request, db: AsyncSession = Depends(get_db)):
    """캠페인 관리 뷰 (피싱 작전 생성/실행/통계)"""
    return await _render_page(
        request=request,
        template_name="campaigns.html",
        active_tab="campaigns_list",
        page_title="캠페인 관리",
        page_desc="훈련용 피싱 메일 템플릿과 대상 그룹을 묶어 훈련 캠페인을 생성·실행하고 감염률 통계를 확인합니다.",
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
        page_desc="훈련 캠페인 실행으로 임직원에게 발송된 피싱 메일 전송 결과 및 고유 토큰을 조회합니다.",
        db=db
    )


# 레거시 경로 호환 리다이렉트
@app.get("/campaigns/list", include_in_schema=False)
@app.get("/campaigns/dispatch", include_in_schema=False)
async def redirect_legacy_campaigns():
    return RedirectResponse(url="/campaigns")


@app.get("/phishing", include_in_schema=False)
@app.get("/phishing/dispatch", include_in_schema=False)
@app.get("/phishing/list", include_in_schema=False)
@app.get("/phishing/test", include_in_schema=False)
async def redirect_legacy_phishing():
    return RedirectResponse(url="/phishing/preview")


@app.get("/phishing/preview", include_in_schema=False)
async def get_phishing_preview_page(request: Request, db: AsyncSession = Depends(get_db)):
    """훈련용 피싱 메일 템플릿 미리보기 뷰 - 실제 발송 없이 템플릿을 수신자 정보에 맞춰 미리 확인"""
    return await _render_page(
        request=request,
        template_name="phishing_preview.html",
        active_tab="phishing_preview",
        page_title="훈련용 피싱 메일 템플릿 미리보기",
        page_desc="훈련용 피싱 메일 템플릿을 수신자 성명·제목에 맞춰 실시간으로 미리 확인합니다. (실제 발송 없음)",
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


# 피싱 훈련 이메일 링크가 가리키는 실제 랜딩(로그인 폼) 페이지 정의
# 경로 -> (template_id, 제목, 안내문구, 버튼문구, 강조색)
PHISHING_LANDING_PAGES = {
    "/phishing/hr-salary-update": (
        "hr_salary_update", "성과급 · 연봉 명세서 확인",
        "개인 연봉/성과급 명세서 열람을 위해 로그인이 필요합니다.", "명세서 확인하기", "#0d9488"),
    "/phishing/security-notice": (
        "security_notice", "사내 계정 보안 재인증",
        "계정 보호를 위해 사내 통합 계정으로 다시 로그인해 주세요.", "계정 재인증하기", "#0284c7"),
    "/phishing/security-incident-warning": (
        "security_incident_warning", "비정상 접속 차단 및 계정 보호",
        "해외 미승인 로그인 시도가 감지되었습니다. 본인 확인을 위해 로그인해 주세요.", "계정 보호하기", "#dc2626"),
}


async def _render_phishing_landing(request: Request, token: str = "", db: AsyncSession = Depends(get_db)):
    """피싱 훈련 이메일 링크 클릭 시 노출되는 모의 로그인 랜딩 페이지 (email_token 기반 사용자 탐지/감점)"""
    template_id, heading, subheading, cta, accent = PHISHING_LANDING_PAGES[request.url.path]
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    await record_landing_click(db, token, client_ip, user_agent, template_id)

    return templates.TemplateResponse(
        request=request,
        name="landing.html",
        context={
            "heading": heading,
            "subheading": subheading,
            "cta": cta,
            "accent": accent,
            "token": token or "",
            "api_base": settings.API_V1_STR,
        },
    )


for _landing_path in PHISHING_LANDING_PAGES:
    app.add_api_route(_landing_path, _render_phishing_landing, methods=["GET"], include_in_schema=False)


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
