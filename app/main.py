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
from app.core.mailer import get_available_templates
from app.models.user import User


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

    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context={
            "active_tab": active_tab,
            "page_title": page_title,
            "page_desc": page_desc,
            "users": users,
            "phishing_templates": get_available_templates(template_type="phishing"),
            "email_templates": get_available_templates(template_type="phishing"),
            "campaign_templates": get_available_templates(template_type="campaign"),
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


@app.get("/phishing", include_in_schema=False)
async def get_phishing_page():
    return RedirectResponse(url="/phishing/dispatch")


@app.get("/phishing/dispatch", include_in_schema=False)
async def get_phishing_dispatch_page(request: Request, db: AsyncSession = Depends(get_db)):
    """피싱 메일 훈련 발송 & 미리보기 뷰"""
    return await _render_page(
        request=request,
        template_name="phishing_dispatch.html",
        active_tab="phishing_dispatch",
        page_title="피싱 메일 훈련 발송 & 미리보기",
        page_desc="피싱 이메일 템플릿 미리보기 및 즉시 훈련 발송",
        db=db
    )


@app.get("/phishing/list", include_in_schema=False)
async def get_phishing_list_page(request: Request, db: AsyncSession = Depends(get_db)):
    """피싱 메일 발송 내역 & 목록 뷰"""
    return await _render_page(
        request=request,
        template_name="phishing_list.html",
        active_tab="phishing_list",
        page_title="피싱 메일 발송 내역 & 목록",
        page_desc="사내 임직원 대상 발송된 피싱 훈련 이메일 전송 결과 및 고유 토큰 관리",
        db=db
    )


@app.get("/campaigns", include_in_schema=False)
async def get_campaigns_page():
    return RedirectResponse(url="/campaigns/dispatch")


@app.get("/campaigns/dispatch", include_in_schema=False)
async def get_campaigns_dispatch_page(request: Request, db: AsyncSession = Depends(get_db)):
    """캠페인 훈련 발송 & 미리보기 뷰"""
    return await _render_page(
        request=request,
        template_name="campaign_dispatch.html",
        active_tab="campaigns_dispatch",
        page_title="캠페인 훈련 발송 & 미리보기",
        page_desc="캠페인 전용 안내 이메일 템플릿 미리보기 및 훈련 발송",
        db=db
    )


@app.get("/campaigns/list", include_in_schema=False)
async def get_campaigns_list_page(request: Request, db: AsyncSession = Depends(get_db)):
    """캠페인 관리 & 프로젝트 목록 뷰"""
    return await _render_page(
        request=request,
        template_name="campaigns.html",
        active_tab="campaigns_list",
        page_title="캠페인 관리 & 프로젝트 목록",
        page_desc="사내 부서별 보안 인식 훈련 프로젝트 등록, 실행 및 상태 관리",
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
