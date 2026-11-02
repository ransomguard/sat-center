from typing import List, Dict

from app.core.config import settings
from app.core.landing import landing_page_labels

from .mailer import lookalike_base_for_landing


# QR 연결 대상으로 랜딩 페이지 외에 선택 가능한 '결과 안내 페이지' slug
QR_RESULT_VIEW_PAGE = "result-view"
_RESULT_VIEW_OPTION = {
    "slug": QR_RESULT_VIEW_PAGE,
    "label": "결과 안내 페이지 (스캔 즉시 노출 · 안내파일 자동 다운로드)",
}


def qr_connection_options() -> List[Dict[str, str]]:
    """QR 연결 대상 목록 (랜딩 페이지 + 결과 안내 페이지). 드롭다운/페이지 컨텍스트 공용 소스."""
    return landing_page_labels() + [_RESULT_VIEW_OPTION]


def qr_target_url(page_slug: str, token: str) -> str:
    """
    QR에 인코딩할 접속 URL을 만든다.
    - 'result-view' 선택 시: 결과 안내 페이지로 바로 연결하며 안내파일 자동 다운로드를 켠다
      (download_notice_file=true). 결과 페이지는 센터 실제 주소(BASE_URL)에 있다.
    - 그 외(랜딩 페이지) 선택 시: 사이트별 룩얼라이크 서브도메인으로 연결하며
      download_notice_file은 붙이지 않는다.
    """
    if page_slug == QR_RESULT_VIEW_PAGE:
        base = settings.BASE_URL.rstrip("/")
        return f"{base}/result-view?tracks=qr_scan&download_notice_file=true&token={token}"
    landing_base = lookalike_base_for_landing(page_slug)
    sep = "&" if "?" in landing_base else "?"
    return f"{landing_base}{sep}tracks=qr_scan&token={token}"
