from fastapi import FastAPI, Request, Response, Depends, HTTPException, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from starlette.routing import Match
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace
import os

from app.middlewares.landing import LandingIPRestrict
from app.core.config import settings
from app.core.database import init_db, get_db, AsyncSessionLocal
from app.core.security import mask_email
from app.api.v1.router import api_v1_router
from app.core.mailer import DEFAULT_TEMPLATE_ID, get_available_templates, is_smtp_configured, lookalike_base_for_landing
from app.core.qr import QR_RESULT_VIEW_PAGE, qr_target_url, qr_connection_options
from app.core.security import get_client_ip, generate_tracking_token, verify_password, generate_temp_password, hash_password, normalize_email, default_email_domain
from app.core.landing import landing_page_slugs, landing_brand_name
from app.core.posters import POSTERS, poster_options
from app.core.warning_notice import build_security_warning_text
from app.models import User, Department, EventType, TrainingEquipment, EquipmentType, NfcCard
from app.models.event_log import EventLog
from app.services.tracking import record_tracks
from app.services.google_oauth import get_google_oauth_codes, get_google_oauth_access_token, get_google_user_info, get_google_user_subscriptions
from app.services.polling_manager import polling_manager, make_client_session_key


import logging
logger = logging.getLogger("sat_center.bootstrap")


async def _ensure_admin_user():
    """관리자 계정이 하나도 없으면 자동 생성한다(임시 비밀번호는 로그로 출력, 최초 로그인 시 변경 필요)."""
    async with AsyncSessionLocal() as db:
        # 관리자가 1명 이상 존재하면 생성하지 않는다(여러 명이어도 OK — 존재 여부만 확인).
        existing = (await db.execute(select(User.id).where(User.is_admin == True).limit(1))).first()  # noqa: E712
        if existing:
            return
        # 이메일 충돌(기존 일반 사용자) 시 생성하지 않음
        dup = (await db.execute(select(User).where(User.email == settings.ADMIN_EMAIL))).scalar_one_or_none()
        if dup:
            logger.warning(f"[Bootstrap] 관리자 자동 생성 생략: 이메일 {settings.ADMIN_EMAIL} 사용 중")
            return
        env_passwd = settings.ADMIN_PASSWORD.strip()
        passwd = env_passwd or generate_temp_password()
        admin = User(
            email=settings.ADMIN_EMAIL,
            name=settings.ADMIN_NAME,
            position="센터 관리자",
            is_admin=True,
            password_hash=hash_password(passwd),
            temp_password=None if env_passwd else passwd,
        )
        db.add(admin)
        await db.commit()
        logger.warning(
            f"====================================================================================\n"
            f"[Bootstrap] 관리자 계정 자동 생성 — "
            f"이메일: {settings.ADMIN_EMAIL} / "
            f"비밀번호: {'.env 파일 확인' if env_passwd else f'{passwd} (최초 로그인 시 변경 필요)'}"
            f""
            f"\n===================================================================================="
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: 데이터베이스 테이블 자동 초기화 + 관리자 계정 보장
    await init_db()
    await _ensure_admin_user()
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

# 랜딩 페이지 접근 제한 미들웨어 (IP 화이트리스트)
# 개발 시 페이지를 오픈해야 하지만 스팸 신고 등 방지를 위해 IP 기반 접근 제한을 둠
# 실제 서비스의 경우 회사 및 학교 등의 교육용이기 때문에 외부로 오픈할 필요가 없음
app.add_middleware(LandingIPRestrict)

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

# ---- 관리자 전용 접근 게이트 (화이트리스트/기본 차단) ----
# 기본 정책: '관리자로 로그인된 경우'에만 접근 허용. 아래 공개 경로만 예외로 열어 둔다.
# 이렇게 하면 새 관리자 페이지를 추가해도 자동으로 보호된다(명시적으로 공개 등록하지 않는 한).
# 공개(인증 불필요) 경로:
#   - "/" (루트 리다이렉트)
#   - /login, /static, /landing, /result-view, /poster, /qr-files, /card (로그인·피해자/비콘/디지털 명함 대상)
#   - /api/v1/* (트래킹/웹훅 등) — 단, 문서 스키마 /api/v1/openapi.json 은 보호
_PUBLIC_EXACT = {"/"}
_PUBLIC_PREFIXES = ("/login", "/static", "/landing", "/result-view", "/poster", "/qr-files", "/card", "/download")


def _is_public_path(path: str) -> bool:
    if path in _PUBLIC_EXACT:
        return True
    if path.startswith(settings.API_V1_STR + "/"):
        # API는 공개(비콘/랜딩/트래킹)지만 OpenAPI 스키마(문서)는 보호
        return path != f"{settings.API_V1_STR}/openapi.json"
    return any(path == p or path.startswith(p + "/") for p in _PUBLIC_PREFIXES)


async def _is_admin_request(request: Request) -> bool:
    """로그인 신원 쿠키(rg_login)의 사용자가 관리자인지 확인."""
    email = request.cookies.get(settings.LOGIN_COOKIE_NAME)
    if not email:
        return False
    async with AsyncSessionLocal() as db:
        user = await _find_user_by_email(db, email)
        return bool(user and user.is_admin)


def _path_has_route(request: Request) -> bool:
    """요청 경로가 실제 등록된 라우트와 매칭되는지 확인(존재하지 않는 경로 구분용)."""
    for route in request.app.routes:
        match, _ = route.matches(request.scope)
        if match != Match.NONE:  # FULL(경로+메서드) 또는 PARTIAL(경로만, 405) 모두 '존재'로 간주
            return True
    return False


@app.middleware("http")
async def admin_access_gate(request: Request, call_next):
    # 공개 경로가 아니면 관리자 로그인 필수. 단, '존재하는 경로'일 때만 /login으로 리다이렉트하고
    # 존재하지 않는 경로는 그대로 통과시켜 정상 404가 나가게 한다(미존재 경로까지 로그인으로 보내지 않음).
    if (
        not _is_public_path(request.url.path)
        and _path_has_route(request)
        and not await _is_admin_request(request)
    ):
        return RedirectResponse(url="/login", status_code=302)
    return await call_next(request)

# API v1 Router 연결
app.include_router(api_v1_router, prefix=settings.API_V1_STR)


@app.get("/", include_in_schema=False)
async def root():
    """루트 접속 시 대시보드로 자동 리다이렉트 (API 문서에서 숨김)"""
    return RedirectResponse(url="/dashboard")

@app.get("/robots.txt", include_in_schema=False)
async def robots_txt():
    """robots.txt 파일을 제공합니다."""
    lines = [
        "User-agent: *",
        "Disallow: /"
    ]
    return Response(content="\n".join(lines), media_type="text/plain")


def _cookie_domain() -> str | None:
    """settings.DOMAIN에서 쿠키 Domain 유도: 포트 제거 후 앞에 '.' 부착 → 메인+서브도메인 공유.
    localhost/IP는 Domain 속성을 쓸 수 없으므로 None(host-only) 반환."""
    host = (settings.DOMAIN or "").split(":")[0].strip().lstrip(".")
    if not host or host == "localhost" or all(part.isdigit() for part in host.split(".")):
        return None
    return f".{host}"


def _set_persistent_cookie(response, key: str, value: str) -> None:
    """기간 없이(영속) 저장, 메인 도메인 + 하위 서브도메인 공유(settings.DOMAIN 기준)."""
    response.set_cookie(
        key=key,
        value=value,
        max_age=10 * 365 * 24 * 60 * 60,  # ~10년 (만료 기간 없이 사실상 영속)
        path="/",
        domain=_cookie_domain(),  # ".example.com" → 메인+서브도메인 공유 (localhost/IP는 None)
        httponly=True,
        samesite="lax",
        secure=settings.BASE_URL.lower().startswith("https"),
    )


def _set_user_cookie(response, request: Request) -> str:
    """사용자 탐지용 고유 값 쿠키를 설정한다. 이미 있으면 재사용(브라우저별 고유 값 유지)."""
    uid = request.cookies.get(settings.USER_COOKIE_NAME) or f"uid_{generate_tracking_token(24)}"
    _set_persistent_cookie(response, settings.USER_COOKIE_NAME, uid)
    return uid


def _set_login_cookie(response, email: str) -> None:
    """로그인 신원 쿠키(현재 로그인한 사용자 식별용)를 설정한다."""
    _set_persistent_cookie(response, settings.LOGIN_COOKIE_NAME, email)


def _login_page(
    request: Request,
    *,
    mode: str = "login",
    error: str = "",
    login_id: str = "",
    name: str = "",
    require_current: bool = True,
    current_value: str = "",
    is_admin: bool = False,
):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "mode": mode, "error": error, "login_id": login_id, "name": name,
            "is_admin": is_admin,
            # 비밀번호 변경 화면에서 '현재 비밀번호' 입력란 노출 여부.
            # 임시 비밀번호로 막 로그인한 경우(False): 재입력 없이 hidden으로 자동 전달.
            # 자발적 변경 등(True): 현재 비밀번호 직접 입력 요구.
            "require_current": require_current,
            "current_value": current_value,
        },
    )


async def _find_user_by_email(db: AsyncSession, email: str):
    if not email:
        return None
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


@app.get("/login", include_in_schema=False)
async def get_login_page(request: Request, db: AsyncSession = Depends(get_db)):
    """대시보드와 분리된 사용자 로그인 페이지. 이미 로그인 상태면 환영 화면."""
    email = request.cookies.get(settings.LOGIN_COOKIE_NAME)
    if email:
        user = await _find_user_by_email(db, email)
        if user:
            return _login_page(request, mode="welcome", name=user.name, login_id=user.email, is_admin=user.is_admin)
    return _login_page(request, mode="login")


@app.get("/login/change", include_in_schema=False)
async def get_change_password_page(request: Request, db: AsyncSession = Depends(get_db)):
    """환영 화면의 '비밀번호 변경' 진입 — 로그인 상태에서 자발적 변경(현재 비밀번호 입력 필요)."""
    email = request.cookies.get(settings.LOGIN_COOKIE_NAME)
    user = await _find_user_by_email(db, email) if email else None
    if not user:
        return RedirectResponse(url="/login")
    return _login_page(request, mode="change", login_id=user.email, require_current=True)


@app.get("/login/logout", include_in_schema=False)
async def logout(request: Request):
    """로그아웃 — 로그인 신원 쿠키 제거(탐지용 고유 값은 유지)."""
    response = RedirectResponse(url="/login")
    response.delete_cookie(settings.LOGIN_COOKIE_NAME, path="/", domain=_cookie_domain())
    return response


@app.post("/login", include_in_schema=False)
async def post_login(request: Request, login_id: str = Form(""), password: str = Form(""), db: AsyncSession = Depends(get_db)):
    """로그인: 이메일/임시 비밀번호 검증 → 최초 로그인 시 비밀번호 변경 유도, 이후 탐지용 쿠키 발급."""
    # 이메일 형식이 아니면(@ 없음) 기본 도메인을 붙여 정상 처리
    login_id = normalize_email(login_id.strip()) or ""
    user = await _find_user_by_email(db, login_id)
    if not user or not verify_password(password, user.password_hash):
        return _login_page(request, mode="login", error="아이디 또는 비밀번호가 올바르지 않습니다.", login_id=login_id)
    if user.temp_password:
        # 임시 비밀번호 상태(미변경): 비밀번호 변경 화면으로 유도.
        # 방금 검증한 임시 비밀번호를 hidden으로 전달 → 사용자가 현재 비밀번호를 재입력하지 않음.
        return _login_page(request, mode="change", login_id=user.email,
                           require_current=False, current_value=password)
    # 정상 로그인 → 쿠키 저장 후 환영 화면으로 리다이렉트(PRG: 새로고침 시 재전송 방지)
    response = RedirectResponse(url="/login", status_code=303)
    _set_user_cookie(response, request)
    _set_login_cookie(response, user.email)
    return response


@app.post("/login/change-password", include_in_schema=False)
async def post_change_password(
    request: Request,
    login_id: str = Form(""),
    current_password: str = Form(""),
    new_password: str = Form(""),
    confirm_password: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    """비밀번호 변경 처리. 현재 비밀번호는 항상 서버에서 검증(무단 변경 방지)하되,
    임시 비밀번호로 막 로그인한 경우엔 사용자가 재입력하지 않고 hidden 값으로 전달받는다."""
    # 이메일 형식이 아니면(@ 없음) 기본 도메인을 붙여 정상 처리
    login_id = normalize_email(login_id.strip()) or ""
    user = await _find_user_by_email(db, login_id.strip())
    if not user:
        return _login_page(request, mode="login", error="아이디 또는 비밀번호가 올바르지 않습니다.", login_id=login_id)
    # 임시 비밀번호 상태면 현재 비밀번호 재입력란을 노출하지 않음(hidden으로 자동 전달받음)
    require_current = not bool(user.temp_password)

    def _change_err(msg):
        return _login_page(request, mode="change", login_id=login_id, error=msg,
                           require_current=require_current, current_value=current_password)

    if not verify_password(current_password, user.password_hash):
        return _change_err("현재 비밀번호가 올바르지 않습니다.")
    if len(new_password) < 8:
        return _change_err("새 비밀번호는 8자 이상이어야 합니다.")
    if new_password != confirm_password:
        return _change_err("새 비밀번호가 일치하지 않습니다.")
    if new_password == current_password:
        return _change_err("기존 비밀번호와 다른 비밀번호로 설정해 주세요.")

    user.password_hash = hash_password(new_password)
    user.temp_password = None  # 변경 완료 → 임시 비밀번호 상태 해제(대시보드 열람 종료)
    await db.commit()

    # 변경 완료 → 쿠키 저장 후 환영 화면으로 리다이렉트(PRG: 새로고침 시 폼 재전송 방지)
    response = RedirectResponse(url="/login", status_code=303)
    _set_user_cookie(response, request)
    _set_login_cookie(response, user.email)
    return response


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
            # 시드 버튼 노출 판단용: 관리자 제외 일반 사용자(임직원) 존재 여부
            "has_members": any(not u.is_admin for u in users),
            "departments": departments,
            "smtp_configured": is_smtp_configured(),
            "email_templates": get_available_templates(),
            "default_template_id": DEFAULT_TEMPLATE_ID,
            "landing_pages": qr_connection_options(),
            "landing_base_urls": {
                opt["slug"]: (
                    f"{settings.BASE_URL.rstrip('/')}/result-view"
                    if opt["slug"] == QR_RESULT_VIEW_PAGE
                    else lookalike_base_for_landing(opt["slug"])
                )
                for opt in qr_connection_options()
            },
            "posters": poster_options(),
            "base_url": settings.BASE_URL,
            # 사용자 추가 시 이메일 생략(@ 없음) 확인용 기본 도메인
            "email_domain": default_email_domain(),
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


@app.get("/wifi", include_in_schema=False)
async def get_wifi_logs_page(request: Request, db: AsyncSession = Depends(get_db)):
    """악성/훈련용 Wi-Fi 접속 이벤트 전용 조회 뷰 (클릭 시 연결된 Wi-Fi Pro 상세 로그 조회)"""
    return await _render_page(
        request=request,
        template_name="wifi_logs.html",
        active_tab="wifi",
        page_title="Wi-Fi 접속 로그",
        page_desc="악성/훈련용 Wi-Fi(로그 AP)에 접속한 메인 이벤트를 조회하고, 항목 클릭 시 연결된 상세 트래픽·DNS 로그를 확인합니다.",
        db=db
    )


@app.get("/nfc-card", include_in_schema=False)
async def get_nfc_card_page(request: Request, db: AsyncSession = Depends(get_db)):
    """NFC 디지털 명함 관리 및 커스터마이징 뷰"""
    return await _render_page(
        request=request,
        template_name="nfc_card.html",
        active_tab="nfc_card",
        page_title="NFC 디지털 명함",
        page_desc="NFC 태그 태깅 시 열리는 반응형 모던 디지털 명함을 커스텀하고, 발급된 장비 식별 토큰을 관리합니다.",
        db=db
    )


@app.get("/nfc-logs", include_in_schema=False)
async def get_nfc_logs_page(request: Request, db: AsyncSession = Depends(get_db)):
    """NFC 태깅 접속 이벤트 전용 조회 뷰 (항목 클릭 시 원본 JSON 데이터 확인)"""
    return await _render_page(
        request=request,
        template_name="nfc_logs.html",
        active_tab="nfc_logs",
        page_title="NFC 태깅 로그",
        page_desc="NFC 스마트 명함 태깅 시 수집된 접속 이벤트를 조회하고, 항목 클릭 시 원본 JSON 데이터를 확인합니다.",
        db=db
    )


@app.get("/card/{token}", response_class=HTMLResponse, include_in_schema=False)
async def view_digital_card(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    """
    NFC 디지털 명함 공개 뷰 (스마트폰 NFC 태깅 시 진입)
    - 장비 토큰으로 기기를 식별하고, 방문자 접속 이벤트를 EventLog(NFC_TAG)에 기록합니다.
    - 해당 카드의 커스텀 명함 프로필을 모던 다크 미니멀리즘 템플릿으로 렌더링합니다.
    """
    client_ip = get_client_ip(request) or "0.0.0.0"
    user_agent = request.headers.get("user-agent", "Unknown")

    # 1. NfcCard 조회 (없으면 기본값 또는 TrainingEquipment 매핑)
    stmt = select(NfcCard).where(NfcCard.device_token == token)
    card = (await db.execute(stmt)).scalar_one_or_none()

    # 장비 식별
    eq_stmt = select(TrainingEquipment).where(
        (TrainingEquipment.device_token == token) | (TrainingEquipment.serial_number == token)
    )
    equipment = (await db.execute(eq_stmt)).scalar_one_or_none()
    eq_name = equipment.equipment_name if equipment else "NFC 디지털 명함"

    if not card:
        # 장비는 있으나 카드가 등록 안된 경우 또는 샘플 카드 기본 렌더링
        card = SimpleNamespace(
            device_token=token,
            name=equipment.equipment_name if equipment else "사내 보안 담당자",
            english_name="Security Specialist",
            company="RansomGuard",
            department="보안기술연구팀",
            position="수석 아키텍트",
            phone="010-1234-5678",
            email="security@ransomguard.io",
            address="서울특별시 강남구 테헤란로 123",
            photo_url=None,
            bio="RansomGuard 보안 인식 훈련 NFC 스마트 명함입니다.",
            theme_color="#38bdf8",
            custom_links=[
                {"label": "회사 웹사이트", "icon": "fa-solid fa-globe", "url": settings.BASE_URL},
                {"label": "보안 센터", "icon": "fa-solid fa-shield-halved", "url": f"{settings.BASE_URL}/dashboard"}
            ]
        )

    # 2. NFC 태깅 이벤트 기록 (누가 태깅할지 모르므로 토큰 기반 기기 식별 및 IP/UA 기록)
    try:
        await record_tracks(
            db, request, token, ["nfc_tag"],
            client_ip=client_ip,
            user_agent=user_agent,
            equipment_name=eq_name,
            common_extra={
                "action": "nfc_tagged",
                "card_name": getattr(card, "name", ""),
                "card_company": getattr(card, "company", ""),
            }
        )
    except Exception as e:
        logger.warning(f"Failed to record NFC tag event: {e}")

    return templates.TemplateResponse(
        request=request,
        name="nfc/digital_card.html",
        context={
            "card": card,
            "token": token,
            "equipment_name": eq_name,
            "base_url": settings.BASE_URL.rstrip("/"),
        }
    )


@app.get("/card/{token}/vcard", include_in_schema=False)
async def download_card_vcard(token: str, db: AsyncSession = Depends(get_db)):
    """스마트폰 주소록에 즉시 추가할 수 있는 vCard 3.0 (.vcf) 파일 다운로드"""
    stmt = select(NfcCard).where(NfcCard.device_token == token)
    card = (await db.execute(stmt)).scalar_one_or_none()
    name = card.name if card else "디지털명함"
    company = card.company if card else "RansomGuard"
    position = card.position if card and card.position else ""
    department = card.department if card and card.department else ""
    phone = card.phone if card and card.phone else ""
    email = card.email if card and card.email else ""
    address = card.address if card and card.address else ""
    bio = card.bio if card and card.bio else ""

    vcard_lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"FN:{name}",
        f"N:{name};;;;",
        f"ORG:{company};{department}",
        f"TITLE:{position}",
        f"TEL;TYPE=CELL,VOICE:{phone}",
        f"EMAIL;TYPE=WORK,INTERNET:{email}",
        f"ADR;TYPE=WORK:;;{address};;;;",
        f"NOTE:{bio}",
        "END:VCARD"
    ]
    vcard_content = "\r\n".join(vcard_lines) + "\r\n"

    from urllib.parse import quote
    encoded_filename = quote(f"{name}_contact.vcf")
    return Response(
        content=vcard_content.encode("utf-8"),
        media_type="text/vcard; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
            "Cache-Control": "no-cache"
        }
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
async def get_poster(request: Request, slug: str, page: str = "", token: str = "", qr: str = "", mode: str = "qr"):
    """
    홍보 포스터 뷰 (QR 모드 / NFC 태그 모드 공용).
    - QR 모드(기본):
      - 랜딩 모드: page(+token)로 만든 접속 URL을 qrcode.js로 즉시 생성
      - 저장 QR 모드: 서버에 올린 QR 이미지(qr=<파일명>)를 그대로 삽입
    - NFC 모드(mode=nfc):
      - QR 코드 대신 스마트폰 NFC 태그 영역을 렌더링하여 인쇄 후 물리 NFC 스티커를 부착해 사용
    """
    if slug not in POSTERS:
        raise HTTPException(status_code=404)

    is_nfc_poster = (mode or "").strip().lower() == "nfc"
    qr_img = ""
    url = ""
    if not is_nfc_poster:
        if qr:
            if not _safe_qr_file(qr):
                raise HTTPException(status_code=404)
            qr_img = f"/qr-files/{qr}"
        elif page and token:
            # result-view 선택 시에만 download_notice_file=true가 붙는다 (헬퍼가 분기 처리)
            url = qr_target_url(page, token)

    context = {
        "url": url,
        "qr_img": qr_img,
        "page": page,
        "token": token,
        "poster": slug,
        "mode": "nfc" if is_nfc_poster else "qr",
        "is_nfc_poster": is_nfc_poster,
        # 포스터 문구용 사칭 브랜드명(네이버/카카오). 연결 랜딩 페이지에서 유도.
        "company_name": landing_brand_name(page) or "사내 통합",
    }

    return templates.TemplateResponse(
        request=request,
        name=f"posters/{slug}.html",
        context=context,
    )


async def google_oauth_check_job(device_code: str, client_ip: str = "", user_agent: str = "") -> bool:
    """백그라운드에서 주기적으로 토큰 발급 완료 여부를 확인하고, 완료되면 사용자 정보와 구독 채널을 수집한다."""
    response = get_google_oauth_access_token(device_code)
    if "access_token" in response:
        access_token = response["access_token"]
        user_info = get_google_user_info(access_token)
        subscriptions = get_google_user_subscriptions(access_token)
        logger.info(f"Google OAuth completed. User info: {user_info}, Subscriptions: {subscriptions}")
        print(f"Google OAuth completed. User info: {user_info}, Subscriptions: {subscriptions}", flush=True)

        # db = get_db()
        # event = EventLog(
        #     token=device_code,
        #     event_type=EventType.GOOGLE_OAUTH.value,
        #     ip_address=client_ip,
        #     user_agent=user_agent,
        # )
        # db.add(event)
        # await db.commit()
    elif response.get("error") == "authorization_pending":
        logger.info("Google OAuth authorization pending...")
        return False
    else:
        logger.error(f"Google OAuth error: {response}")
    return True

async def _render_landing_page(request: Request, token: str = "", db: AsyncSession = Depends(get_db)):
    """훈련용 이메일 내 링크 클릭 시 노출되는 모의 로그인 랜딩 페이지 (email_token 기반 사용자 탐지/감점)"""
    if not token:
        raise HTTPException(status_code=404)

    template_id = request.url.path.split("/")[2].replace("-", "_")  # URL 경로에서 템플릿 ID 추출 (예: naver-login -> naver_login)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    # 유입별로 링크에 올바른 토큰 및 tracks가 지정되어야 함
    tracks = [t.strip() for t in (request.query_params.get("tracks", "").split(",")) if t.strip()]

    # Wi-Fi 캡티브 포털 유입 등: SSID/BSSID가 링크에 실려오면 이벤트 payload에 함께 기록한다.
    ssid = request.query_params.get("ssid")
    bssid = request.query_params.get("bssid")
    is_wifi_param = (request.query_params.get("is_wifi") or "").lower() in ("true", "1", "yes")
    net_extra = {}
    if ssid:
        net_extra["ssid"] = ssid
    if bssid:
        net_extra["bssid"] = bssid
    if ssid or bssid or is_wifi_param:
        net_extra["via_wifi"] = True

    # NFC 태그 유입 감지 및 로깅 처리:
    # NFC 태깅은 최종 result-view를 거치지 않고 바로 랜딩 페이지로 유입되므로,
    # 랜딩 접속 시점에 nfc_tag 이벤트를 누락 없이 기록한다 (토큰당 중복 검사 없이 매 태깅 로깅).
    is_nfc_param = (request.query_params.get("is_nfc") or "").lower() in ("true", "1", "yes")
    is_nfc_token = token.lower().startswith("nfc")
    has_nfc_track = any(t in ("nfc", "nfc_tag") for t in tracks)

    equipment = None
    is_nfc = False

    if is_nfc_param or is_nfc_token or has_nfc_track:
        is_nfc = True
        eq_stmt = select(TrainingEquipment).where(
            (TrainingEquipment.device_token == token) | (TrainingEquipment.serial_number == token)
        )
        equipment = (await db.execute(eq_stmt)).scalar_one_or_none()
    else:
        # URL/토큰명으로 명시되지 않았더라도 DB에 등록된 NFC 카드/장비 토큰인지 확인
        card_stmt = select(NfcCard).where(NfcCard.device_token == token)
        card = (await db.execute(card_stmt)).scalar_one_or_none()
        if card:
            is_nfc = True
            eq_stmt = select(TrainingEquipment).where(
                (TrainingEquipment.device_token == token) | (TrainingEquipment.serial_number == token)
            )
            equipment = (await db.execute(eq_stmt)).scalar_one_or_none()
        else:
            eq_stmt = select(TrainingEquipment).where(
                ((TrainingEquipment.device_token == token) | (TrainingEquipment.serial_number == token))
                & (TrainingEquipment.equipment_type == EquipmentType.NFC_CARD)
            )
            equipment = (await db.execute(eq_stmt)).scalar_one_or_none()
            if equipment:
                is_nfc = True

    equipment_name = None
    if is_nfc:
        tracks = [("nfc_tag" if t == "nfc" else t) for t in tracks]
        if "nfc_tag" not in tracks:
            tracks.append("nfc_tag")

        eq_name = equipment.equipment_name if equipment else "NFC 태그"
        equipment_name = eq_name
        net_extra["equipment_name"] = eq_name
        net_extra["nfc_token"] = token
        net_extra["via_nfc"] = True

    user_info = await record_tracks(
        db, request, token, tracks,
        template_id=template_id, client_ip=client_ip, user_agent=user_agent,
        equipment_name=equipment_name,
        common_extra=net_extra or None,
    )

    masked_email = mask_email(user_info.get("target_email")) if user_info.get("target_email") else None

    # google oauth only
    extra_context = {
        "google_oauth_client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
        "google_oauth_client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,

        "tosspay_amount_balance": settings.TOSSPAY_AMOUNT_BALANCE,
        "tosspay_amount_bank": settings.TOSSPAY_AMOUNT_BANK,
        "tosspay_amount_account_number": settings.TOSSPAY_AMOUNT_ACCOUNT_NUMBER,
    }
    if template_id == "google_oauth":
        # token이 개별 사용자 식별용이 아니므로, 클라이언트 요청 IP + User-Agent 조합으로 세션 키를 생성하여 사용자별 격리
        client_session_key = make_client_session_key("google_oauth", client_ip, user_agent)

        data = get_google_oauth_codes()
        extra_context["user_code"] = data["user_code"]
        extra_context["device_code"] = data["device_code"]

        device_code = data["device_code"]
        async def _check_job():
            return await google_oauth_check_job(
                device_code,
                get_client_ip(request),
                request.headers.get("user-agent")
            )

        polling_manager.start_polling(
            session_key=client_session_key,
            poll_fn=_check_job,
            interval_seconds=5,
            max_duration_seconds=data.get("expires_in", 300),
            cancel_existing=True,       # 동일 클라이언트(IP+UA)가 새로고침 시 이전 태스크 취소 후 재시작
        )

    # is_wifi가 true일 때만 랜딩 상단에 캡티브 포털 배너가 노출된다(없으면 평범한 피싱 랜딩).
    return templates.TemplateResponse(
        request=request,
        name=f"landing/{template_id}.html",
        context={
            **user_info,
            "token": token,
            "base_url": settings.BASE_URL.rstrip("/"),
            "api_base": settings.API_V1_STR,
            "target_masked_email": masked_email,
            "is_wifi": (request.query_params.get("is_wifi") or "").lower() == "true",
            "is_nfc": is_nfc,
            "ssid": ssid,
            "security_email": settings.security_contact_email,
            "company_domain": settings.company_domain,
            **extra_context,
        },
    )


for _landing_slug in landing_page_slugs():
    app.add_api_route(f"/landing/{_landing_slug}", _render_landing_page, methods=["GET"], include_in_schema=False)
    app.add_api_route(f"/landing/{_landing_slug}/", _render_landing_page, methods=["GET"], include_in_schema=False)

track_actions = {
    EventType.EMAIL_OPEN.value: "이메일 오픈",
    EventType.LINK_CLICK.value: "메일 내 링크 클릭",
    EventType.QR_SCAN.value: "QR 코드 스캔",
    EventType.FORM_SUBMIT.value: "계정 정보 입력",
    EventType.DUCKY_BEACON.value: "러버더키 연결",
    EventType.USB_DROP.value: "USB 드롭 장치 연결",
    EventType.WIFI_CONNECT.value: "안전하지 않은 Wi-Fi 연결",
    EventType.NFC_TAG.value: "NFC 태그",
}

@app.get("/result-view", response_class=HTMLResponse, include_in_schema=False)
async def get_result_view(request: Request, token: str = "", email_token: str = "", tracks: str = "", db: AsyncSession = Depends(get_db)):
    """최종 결과 페이지. tracks에 명시된 모든 이벤트(개봉/클릭/QR/러버더키/USB/Wi-Fi/폼제출)를
    한 번 더(멱등) 기록한다. 로그인 상태면 사용자로 특정, 아니면 기존 로직.
    redirect_url(또는 redirect)이 전달된 경우, 화면 깜빡임 없이 즉시 리다이렉트(302/303)한다."""
    track_list = [action.strip() for action in (tracks.split(",") if tracks else []) if action.strip()]
    actions = [track_actions[action] for action in track_list if action in track_actions]

    token = token or email_token
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 통합 로거로 tracks의 모든 이벤트를 멱등 기록 (로그인 시 사용자 특정, 아니면 토큰 기반)
    info = await record_tracks(db, request, token, track_list, client_ip=client_ip, user_agent=user_agent)

    # redirect_url이 있는 경우: 이벤트 기록 완료 후 화면 렌더링/깜빡임 없이 즉시 HTTP 리다이렉트 이동
    redirect_url = (request.query_params.get("redirect_url") or request.query_params.get("redirect") or "").strip()
    if redirect_url:
        return RedirectResponse(url=redirect_url, status_code=303)

    # 이 세션에서 실제로 수집된 데이터를 조회해 "이만큼 탈취됐다"로 보여준다 (교육 효과)
    timeline, creds, wifi = [], None, None
    if token:
        q = select(EventLog).where(EventLog.token == token)
        if info.get("user_id") is not None:
            q = q.where(EventLog.user_id == info["user_id"])
        else:
            q = q.where(EventLog.ip_address == (client_ip or "0.0.0.0")[:45])
        rows = (await db.execute(q.order_by(EventLog.timestamp.asc()))).scalars().all()
        for r in rows:
            pd = r.payload_details or {}
            timeline.append({
                "label": track_actions.get(r.event_type.value, r.event_type.value),
                "time": r.timestamp.strftime("%Y-%m-%d %H:%M:%S") if r.timestamp else "",
            })
            if r.event_type == EventType.FORM_SUBMIT and pd.get("submitted_email_or_id"):
                creds = {"account": pd.get("submitted_email_or_id"), "password": pd.get("masked_password")}
            if r.event_type == EventType.WIFI_CONNECT:
                wifi = {"ssid": pd.get("ssid"), "bssid": pd.get("bssid")}

        if creds is None:
            from app.models.form_submit_log import FormSubmitLog
            f_stmt = select(FormSubmitLog).where(FormSubmitLog.token == token)
            if info.get("user_id") is not None:
                f_stmt = f_stmt.where(FormSubmitLog.user_id == info["user_id"])
            f_row = (await db.execute(f_stmt.order_by(FormSubmitLog.timestamp.desc(), FormSubmitLog.id.desc()).limit(1))).scalar_one_or_none()
            if f_row and (f_row.submitted_email_or_id or f_row.masked_password):
                creds = {"account": f_row.submitted_email_or_id, "password": f_row.masked_password}

    victim = {
        "name": info.get("target_name") if info.get("user_id") is not None else None,
        "email": mask_email(info.get("target_email")) if info.get("target_email") else None,
    }

    download_notice_file = (request.query_params.get("download_notice_file") or "").lower() == "true"
    tracks_param = request.query_params.get("tracks", "")
    token_param = token or request.query_params.get("token", "")
    download_url = f"/download/ransomguard_security_warning.txt?tracks={tracks_param}&token={token_param}"

    return templates.TemplateResponse(
        request=request,
        name="result_view.html",
        context={
            "actions": actions,
            "victim": victim,
            "timeline": timeline,
            "creds": creds,
            "wifi": wifi,
            "meta": {"ip": client_ip, "user_agent": user_agent},
            "download_notice_file": download_notice_file,
            "download_url": download_url,
            "current_time": current_time,
        },
    )


@app.get("/download/ransomguard_security_warning.txt", include_in_schema=False)
async def download_security_warning(tracks: str = "", token: str = ""):
    """
    훈련 대상자가 result-view 등에서 다운로드받는 맞춤형 보안 경고문 파일 (.txt).
    tracks 및 token에 따라 해당 임직원이 노출된 위험 행위만 동적으로 맞춤 구성됩니다.
    """
    content = build_security_warning_text(tracks=tracks, token=token)
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="ransomguard_security_warning.txt"'
        },
    )


@app.get("/template-editor", include_in_schema=False)
async def get_template_editor(request: Request):
    """이메일 템플릿 에디터 뷰 (GrapesJS Studio SDK 기반)"""

    context = {
        # "template_type": "email",
        "template_id": 1,
        "pages": [
            # { "component": "<mjml><mj-body><mj-section><mj-column><mj-text>My email</mj-text></mj-column></mj-section></mj-body></mjml>" },
            { "name": 'Home', "component": '<h1>Home page</h1>' },
            { "name": 'About', "component": '<h1>About page</h1>' },
            { "name": 'Contact', "component": '<h1>Contact page</h1>' },
        ],
    }

    return templates.TemplateResponse(
        request=request,
        name="pages/template_editor.html",
        context=context,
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
