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


@app.get("/dashboard", include_in_schema=False)
async def get_dashboard(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """글래스모피즘 모던 대시보드 뷰 (API 문서에서 숨김)"""
    users_res = await db.execute(select(User).order_by(User.id))
    users = users_res.scalars().all()

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "email_templates": get_available_templates(),
            "users": users
        }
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
