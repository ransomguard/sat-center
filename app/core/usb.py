"""
USB 드롭 훈련용 단일 HTML 템플릿 렌더링.

- 단일 템플릿(usb_drop.html)만 사용한다. 파일을 여는 순간 센터로 비콘이 전송되므로
  보이는 내용은 탐지에 의미가 없다. 제목(문구)·센터 주소·장비 토큰만 context로 주입한다.
- 다운로드 시 저장 파일명은 사용자가 직접 지정하며, 그 파일명(확장자 제외)이 문서 제목으로 쓰인다.
- 이 템플릿은 서버가 라우트로 '서빙'하지 않고, 완성본을 내려받아 USB에 담아 배포한다.
"""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

USB_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "usb"
USB_TEMPLATE_FILE = "usb_drop.html"

DEFAULT_DOWNLOAD_FILENAME = "안내.html"
DEFAULT_TITLE = "안내"

_env = Environment(
    loader=FileSystemLoader(str(USB_TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def sanitize_download_filename(name: str) -> str:
    """다운로드 파일명 정리: 경로 요소 제거, 비어있으면 기본값, .html 확장자 보장."""
    safe = Path(name or "").name.strip()
    if not safe:
        safe = DEFAULT_DOWNLOAD_FILENAME
    if not safe.lower().endswith(".html"):
        safe += ".html"
    return safe


def title_from_filename(name: str) -> str:
    """파일명(확장자 제외)을 문서 제목(문구)으로 사용."""
    stem = Path(sanitize_download_filename(name)).stem
    return stem or DEFAULT_TITLE


def render_usb_template(base_url: str, token: str, title: str, beacon_enabled: bool = True) -> str:
    """
    단일 USB 템플릿을 센터 주소/토큰/제목 주입해 완성본 HTML로 렌더링.
    - beacon_enabled=False: 미리보기용(열람 비콘 미전송, 실제 이벤트 수집 방지)
    - beacon_enabled=True: 다운로드(실배포)용(열람 시 센터로 비콘 전송)
    """
    tmpl = _env.get_template(USB_TEMPLATE_FILE)
    return tmpl.render(
        base_url=(base_url or "").rstrip("/"),
        token=token or "",
        title=title or DEFAULT_TITLE,
        beacon_enabled=beacon_enabled,
    )
