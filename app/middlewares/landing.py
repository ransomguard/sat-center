import re
from ipaddress import ip_address, ip_network

from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from fastapi.exception_handlers import http_exception_handler

from app.core.config import settings
from app.core.security import get_client_ip


# 외부 차단할 경로 프리픽스
PROTECTED_PREFIXES = (
    "/landing/",
)


def _parse_networks(raw: str):
    """TRUSTED_IPS 문자열을 ip_network 목록으로 파싱. 쉼표/공백 혼용 허용, 잘못된 토큰은 무시."""
    nets = []
    for tok in re.split(r"[\s,]+", raw or ""):
        tok = tok.strip()
        if not tok:
            continue
        try:
            nets.append(ip_network(tok, strict=False))  # 호스트 비트가 있어도 허용(192.168.0.1/24 등)
        except ValueError:
            continue
    return nets


ALLOWED = _parse_networks(settings.TRUSTED_IPS)


class LandingIPRestrict(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith(PROTECTED_PREFIXES):
            ip = get_client_ip(request)
            allowed = False
            if ip:
                try:
                    addr = ip_address(ip)
                    allowed = any(addr in net for net in ALLOWED)
                except ValueError:
                    allowed = False
            if not allowed:
                # 주의: BaseHTTPMiddleware 안에서 raise HTTPException(404)를 하면 예외 처리기가
                # 바깥(ServerErrorMiddleware)에서 잡혀 500이 된다. 대신 FastAPI 기본 HTTP 예외
                # 핸들러를 직접 호출해, 실제 미존재 경로의 404와 동일한 응답({"detail":"Not Found"})을
                # 그대로 생성한다(JSON을 손으로 만들지 않음).
                return await http_exception_handler(request, StarletteHTTPException(status_code=404))
        return await call_next(request)
