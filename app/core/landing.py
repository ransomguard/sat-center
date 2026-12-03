"""
훈련용 이메일/QR 링크가 가리키는 랜딩(모의 로그인) 페이지 정의.

- key(slug): URL 경로(`/landing/<slug>`) 및 템플릿 파일명(`templates/landing/<slug의 - 를 _로>.html`)의 기준.
- value(label): 사람이 읽는 표시명 (QR 생성/관리 UI의 select box 등에서 사용).

새 랜딩 페이지 추가 시: 아래 dict에 항목을 추가하고 대응하는 `templates/landing/<slug_underscore>.html` 파일을 만든다.
"""
from pathlib import Path
from typing import List, Dict, Optional, Set, Any
import os
import re

import yaml

from app.core.config import BASE_DIR, settings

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


_COMPOSE_ROOT_CANDIDATES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    "docker-sat-center.yml",
)
_LANDING_REWRITE_RE = re.compile(r"/landing/([A-Za-z0-9_-]+)")
_ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:-|-)([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def _resolve_compose_vars(raw: str) -> str:
    """compose 라벨 내 ${DOMAIN}, ${VAR:-default}, $VAR 변수를 치환한다."""
    def _replace(match: re.Match) -> str:
        var_name = match.group(1) or match.group(4)
        op = match.group(2)
        default_val = match.group(3)

        if var_name == "DOMAIN":
            val = settings.DOMAIN
        else:
            val = os.environ.get(var_name)

        if op == ":-":
            return val if val else (default_val or "")
        if op == "-":
            return val if val is not None else (default_val or "")
        return val if val is not None else match.group(0)

    return _ENV_VAR_RE.sub(_replace, raw)


def _normalize_labels(raw_labels: Any) -> Dict[str, str]:
    """Docker Compose labels(dict 또는 ['k=v', ...] list)를 dict로 정규화한다."""
    if isinstance(raw_labels, dict):
        return {str(k): str(v) for k, v in raw_labels.items() if v is not None}
    if isinstance(raw_labels, list):
        result: Dict[str, str] = {}
        for item in raw_labels:
            if isinstance(item, str) and "=" in item:
                k, v = item.split("=", 1)
                result[k.strip()] = v.strip()
        return result
    return {}


def _load_yaml_dict(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _collect_compose_docs(root_dir: Path) -> List[Dict[str, Any]]:
    """root_dir의 compose 파일과 include된 compose 파일들을 재귀적으로 읽어 반환한다."""
    visited: Set[Path] = set()
    docs: List[Dict[str, Any]] = []

    def _visit(path: Path) -> None:
        try:
            resolved = path.resolve()
        except Exception:
            return
        if resolved in visited or not resolved.is_file():
            return
        visited.add(resolved)

        doc = _load_yaml_dict(resolved)
        if not doc:
            return
        docs.append(doc)

        includes = doc.get("include")
        if not isinstance(includes, list):
            return
        for entry in includes:
            raw_paths: List[str] = []
            if isinstance(entry, str):
                raw_paths.append(entry)
            elif isinstance(entry, dict):
                p = entry.get("path")
                if isinstance(p, str):
                    raw_paths.append(p)
                elif isinstance(p, list):
                    raw_paths.extend(x for x in p if isinstance(x, str))
            for rel in raw_paths:
                _visit(resolved.parent / rel)

    for filename in _COMPOSE_ROOT_CANDIDATES:
        _visit(root_dir / filename)

    return docs


def discover_compose_landing_domains(base_dir: Optional[Path] = None) -> Dict[str, str]:
    """
    Docker Compose 정의 파일에서 랜딩 페이지별 컨테이너에 연결된 도메인 URL을 자동 탐지한다.
    (컨테이너 실행/기동 여부와 무관하게 compose 설정 파일의 labels 기준으로 탐지)

    - 매칭 기준:
      1) `caddy.rewrite` 라벨에 `/landing/<slug>` 패턴이 있는 서비스
      2) 서비스명이 `landing-<slug>` 형태인 서비스
    - 도메인 추출: `caddy` 라벨의 첫 번째 호스트에 `${DOMAIN}` 등을 치환하고
      스킴이 없으면 `https://`를 붙여 반환한다.
    """
    root = base_dir or BASE_DIR
    mapping: Dict[str, str] = {}

    for doc in _collect_compose_docs(root):
        services = doc.get("services")
        if not isinstance(services, dict):
            continue
        for service_name, svc in services.items():
            if not isinstance(svc, dict):
                continue
            labels = _normalize_labels(svc.get("labels"))
            raw_caddy = (labels.get("caddy") or "").strip()
            if not raw_caddy:
                continue

            slug: Optional[str] = None
            rewrite = labels.get("caddy.rewrite") or ""
            m = _LANDING_REWRITE_RE.search(rewrite)
            if m:
                slug = m.group(1)
            elif isinstance(service_name, str) and service_name.startswith("landing-"):
                slug = service_name[len("landing-"):]

            if not slug:
                continue

            resolved_caddy = _resolve_compose_vars(raw_caddy).strip()
            # Caddy는 공백/쉼표로 복수 도메인을 지정할 수 있으므로 첫 번째 호스트 사용
            first_host = re.split(r"[\s,]+", resolved_caddy)[0].strip().rstrip("/")
            if not first_host or "$" in first_host:
                continue

            if first_host.startswith(("http://", "https://")):
                mapping[slug] = first_host
            else:
                mapping[slug] = f"https://{first_host}"

    return mapping


def landing_compose_base_url(page_slug: str, base_dir: Optional[Path] = None) -> Optional[str]:
    """특정 랜딩 페이지 slug에 연결된 compose 도메인 베이스 URL을 반환한다. 없으면 None."""
    return discover_compose_landing_domains(base_dir=base_dir).get(page_slug)
