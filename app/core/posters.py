"""
QR 홍보 포스터 템플릿 정의 (landing 페이지와 **완전히 분리**된 별도 체계).

- 포스터는 QR 이미지를 담아 인쇄/게시하는 '홍보물'이며, QR이 가리키는 랜딩 페이지와는 별개로 관리된다.
- 캠페인/이메일 템플릿(get_available_templates)이나 landing(LANDING_PAGES)과 섞이지 않으므로,
  캠페인 등에서는 이 포스터를 선택/사용할 수 없다.

- key(slug): URL 경로(`/poster/<slug>`) 및 템플릿 파일명(`templates/posters/<slug>.html`)의 기준.
- value(label): 사람이 읽는 표시명.

새 포스터 추가 시: 아래 dict에 항목을 추가하고 대응하는 `templates/posters/<slug>.html` 파일을 만든다.
"""
from typing import List, Dict

POSTERS: Dict[str, str] = {
    "naver-sso": "네이버 간편로그인 전환 포스터",
    "kakao-sso": "카카오 간편로그인 전환 포스터",
    "wifi-event": "무료 Wi-Fi 이벤트 포스터",
    "android-apk-download": "스마트폰 보안 앱 설치 포스터",
    "starbucks-charge": "스타벅스 계좌이체 충전 할인 포스터",
}


def is_valid_poster(slug: str) -> bool:
    return slug in POSTERS


def poster_options() -> List[Dict[str, str]]:
    """select box 등에서 쓰기 좋은 [{slug, label}] 형태 목록 반환."""
    return [{"slug": slug, "label": label} for slug, label in POSTERS.items()]
