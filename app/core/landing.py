"""
훈련용 이메일/QR 링크가 가리키는 랜딩(모의 로그인) 페이지 정의.

- key(slug): URL 경로(`/landing/<slug>`) 및 템플릿 파일명(`templates/landing/<slug의 - 를 _로>.html`)의 기준.
- value(label): 사람이 읽는 표시명 (QR 생성/관리 UI의 select box 등에서 사용).

새 랜딩 페이지 추가 시: 아래 dict에 항목을 추가하고 대응하는 `templates/landing/<slug_underscore>.html` 파일을 만든다.
"""
from typing import List, Dict, Optional

_LANDING_PAGES: Dict[str, str] = {
    "naver-login": "네이버 로그인",
    "kakao-login": "카카오 로그인",
    "wifi-register": "무료 Wi-Fi 회원가입",
    "google-oauth": "Google 계정 기기 인증",
    "tosspay-send": "토스페이 송금",
    "android-apk-download": "스마트폰 보안 앱 설치",
}

_BRAND_OVERRIDE: Dict[str, str] = {
    "wifi-register": "무료 Wi-Fi",
    "google-oauth": "Google",
    "android-apk-download": "스마트폰 보안",
}


def landing_page_slugs() -> List[str]:
    return list(_LANDING_PAGES.keys())


def landing_brand_name(slug: str) -> Optional[str]:
    """slug에 대응하는 사칭 브랜드 표시명(예: 네이버/카카오/무료 Wi-Fi) 반환. 없으면 None."""
    if slug in _BRAND_OVERRIDE:
        return _BRAND_OVERRIDE[slug]
    parts = (_LANDING_PAGES.get(slug) or "").split()  # "네이버 로그인" -> ["네이버", "로그인"]
    return parts[0] if parts else None


def is_valid_landing(slug: str) -> bool:
    return slug in _LANDING_PAGES


def landing_page_label(slug: str) -> Optional[str]:
    """slug에 대응하는 표시명(label) 반환. 없으면 None."""
    return _LANDING_PAGES.get(slug)


def landing_page_labels() -> List[Dict[str, str]]:
    """select box 등에서 쓰기 좋은 [{slug, label}] 형태 목록 반환."""
    return [{"slug": slug, "label": label} for slug, label in _LANDING_PAGES.items()]
