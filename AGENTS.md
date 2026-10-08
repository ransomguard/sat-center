# AGENTS.md - RansomGuard SAT Center Developer & Agent Guide

이 문서는 **RansomGuard Security Awareness Training (SAT) Center** 코드베이스에서 개발 및 유지보수를 수행하는 에이전트 및 개발자를 위한 아키텍처, 핵심 규정, 데이터 모델 및 가이드라인을 정의합니다.

---

## 1. 프로젝트 개요 (Overview)

RansomGuard SAT Center는 사내 임직원의 보안 인식 훈련을 종합 관리하고 수집하는 플랫폼입니다.
피싱 이메일 개봉(`email_open`), 피싱 링크 클릭(`link_click`), 폼 비밀번호 제출 시도(`form_submit`), 최상위 USB 러버더키 비콘(`ducky_beacon`) 등 다각도의 위험 행위 수집 백엔드(FastAPI) 및 글래스모피즘 모던 대시보드 UI를 제공합니다.

---

## 2. 핵심 기술 스택 (Tech Stack)

- **Backend**: Python 3.11+ / FastAPI (Async)
- **ORM & Database**: SQLAlchemy 2.0 (AsyncIO) + `aiosqlite` (SQLite)
- **Validation & Schemas**: Pydantic v2 (`ConfigDict(from_attributes=True)`)
- **Testing**: `pytest`, `pytest-asyncio`, `httpx` (`ASGITransport`)
- **Frontend**: HTML5, Vanilla JavaScript, Custom CSS (Glassmorphism Dark Theme), FontAwesome 6, Chart.js
- **API Documentation**: Scalar API Reference (`/scalar`), Swagger UI (`/swagger`), ReDoc API Docs (`/redoc`)

---

## 3. 디렉터리 구조 (Directory Structure)

```text
center/
├── app/
│   ├── api/
│   │   └── v1/
│   │       ├── users.py        # 사용자(직원) CRUD & 1:N 개인기기 연결 API
│   │       ├── devices.py      # 사용자 개인기기 관리 API
│   │       ├── equipments.py   # 최상위 공유 훈련 전용 장비 API
│   │       ├── tracking.py     # 피싱 트래킹 & 비콘 수집 API (is_simulation 지원)
│   │       ├── stats.py        # KPI 통계 및 이벤트 피드 조회 (is_simulation 필터 지원)
│   │       ├── campaigns.py    # 훈련 캠페인 관리 API
│   │       └── router.py       # API v1 통합 라우터
│   ├── core/
│   │   ├── config.py       # 환경 설정 (Settings)
│   │   ├── database.py     # Async Engine & SessionMaker
│   │   ├── security.py     # 비콘 토큰 검증 & 비밀번호 마스킹 유틸리티
│   │   └── seed.py         # 초기 시드 데이터 (10명 임직원, 관리자 등록 훈련장비 등)
│   ├── models/
│   │   ├── user.py         # User, Department ORM
│   │   ├── device.py       # Device (개인/업무용 기기) ORM
│   │   ├── equipment.py    # TrainingEquipment (최상위 훈련 장비) ORM
│   │   ├── event_log.py    # EventLog (is_simulation 포함) ORM
│   │   └── campaign.py     # Campaign ORM
│   ├── schemas/
│   │   ├── user.py         # User Pydantic 스키마
│   │   ├── device.py       # Device Pydantic 스키마
│   │   ├── equipment.py    # TrainingEquipment Pydantic 스키마
│   │   ├── tracking.py     # 트래킹 요청/응답 Pydantic 스키마
│   │   └── campaign.py     # Campaign Pydantic 스키마
│   ├── static/
│   │   ├── css/
│   │   │   └── dashboard.css   # 다크 글래스모피즘 테마 및 UI 스타일
│   │   └── js/
│   │       └── dashboard.js    # SPA 대시보드 로직 (Hash 라우팅, 시뮬레이션 분리 수신)
│   ├── templates/
│   │   ├── dashboard.html      # 대시보드 메인 HTML 템플릿
│   │   ├── campaigns.html      # 캠페인 관리(생성/실행/통계) 뷰
│   │   ├── campaign_dispatches.html # 캠페인 발송 메일 목록 뷰 (campaign_id 있는 건만)
│   │   ├── phishing_preview.html # 미끼 템플릿 미리보기 뷰 (실제 발송 없음, 성명·제목 실시간 반영)
│   │   ├── landing.html        # 피싱 링크 클릭 시 노출되는 모의 로그인 랜딩 페이지
│   │   └── emails/
│   │       └── phishing/       # 피싱 메일 훈련용 HTML 템플릿 (security_notice.html 등, 캠페인 미끼로 공용 사용)
│   └── main.py             # FastAPI App 엔트리포인트 및 마운트
├── tests/
│   └── test_tracking.py    # 트래킹 및 시뮬레이션 분리 pytest
├── AGENTS.md               # 에이전트 개발 가이드 문서
├── README.md               # 프로젝트 기본 안내
└── requirements.txt        # 의존성 목록
```

---

## 4. 도메인 개념 및 개발 규정 (Business Rules & Domain Concepts)

### 1) 사용자 디바이스 vs 훈련용 디바이스 분리

- **개인/업무용 디바이스 (`Device`)**:
  - 임직원(`User`)에 1:N 종속 연결되는 PC, 노트북, 모바일, 태블릿 등의 디바이스.
  - `/api/v1/users/{user_id}/devices` 엔드포인트를 통해 등록 및 관리.
- **최상위 훈련 전용 장비 (`TrainingEquipment`)**:
  - 사용자별로 종속되지 않고 센터 전체에서 최상위로 독립 관리되는 훈련용 전용 디바이스 (USB 러버더키, USB 드롭, Wi-Fi Pineapple 등).
  - 누가 장비를 등록하였는지 추적할 수 있도록 `created_by_user_id` (FK to `User.id`, nullable)를 선택 저장.

### 2) 실제 훈련 수집 데이터 vs 시뮬레이터 핑 분리 (`is_simulation`)

- 대시보드 Playground 내의 테스트 모의 핑과 실제 사내 임직원 대상 훈련 수집 데이터는 완벽히 분리되어야 함.
- `EventLog` 테이블에 `is_simulation` (`Boolean`, default `False`) 필드가 포함되어 있음.
- **API 규정**:
  - `/api/v1/stats/overview?is_simulation=false`: 메인 대시보드 KPI 및 차트는 실제 훈련 데이터만 집계.
  - `/api/v1/stats/events?is_simulation=true`: 시뮬레이터 전용 피드에 모의 테스트 이력만 렌더링.
  - 트래킹 API 수신 시 `is_simulation: bool` 파라미터 반영.

### 3) 민감정보 마스킹 (Security Compliance)

- 폼 비밀번호 제출 트래킹 (`/track/submit`) 시 입력된 비밀번호는 **절대 평문 저장금지**.
- `app.core.security.mask_sensitive_data()` 함수를 통해 앞 2자리만 남기고 모두 `*`로 마스킹(`Su****************`)하여 저장.

### 4) HTTP 트래킹 비콘 및 유형별 전용 Body 규정

- **POST 전용 & 엔드포인트별 전용 Body DTO 규정**: 모든 트래킹 엔드포인트는 공통 Base DTO(`TrackingPayloadBase`: `token`, `is_simulation`)를 상속하되 불필요한 필드가 제외된 엔드포인트 전용 DTO로 수신합니다:
  - `POST /api/v1/track/pixel`: `EmailPixelPayload` (`token`, `is_simulation`, 선택적 `user_email`)
  - `POST /api/v1/track/click`: `LinkClickPayload` (`token`, `is_simulation`, 선택적 `user_email`)
  - `POST /api/v1/track/submit`: `FormSubmitPayload` (`token`, `is_simulation`, 선택적 `user_email`)
  - `POST /api/v1/track/beacon`: `DuckyBeaconPayload` (`token`, `is_simulation`, 선택적 `mac_or_serial`, 선택적 `user_email`)
  - `POST /api/v1/track/wifi`: `WifiConnectPayload` (`token`, `is_simulation`, 선택적 `mac_or_serial`, `user_email`, `ssid`, `bssid`) — 악성/훈련용 Wi-Fi(로그 AP, Wi-Fi Pineapple) 접속 탐지 → `EventType.WIFI_CONNECT` 기록, 점수 -30
- **훈련 전용 장비(`TrainingEquipment`) 토큰은 선택값**:
  - `token` 키는 최상위 훈련 전용 장비(`TrainingEquipment`)의 식별 값(`device_token` 또는 `serial_number`)이지만 **선택적**입니다.
  - 모든 `track/*` 엔드포인트는 **토큰이 없거나 등록 장비와 일치하지 않아도 이벤트를 수집**합니다(장비명은 매칭 시에만 `payload_details`에 채워짐). 과거의 `{"status":"ignored","recorded":false}` 제외 동작은 폐지되었습니다.
  - 참고: `webhooks`/이메일 `email_token` 계열은 이 규정과 별개이며 기존처럼 토큰 기반으로 조회·처리합니다.
- **다중 탐지 체인 기반 대상 사용자(임직원) 조율**:
  - 사용자 식별은 `token`에 의존하지 않으며, 다음 3가지 탐지 체인을 통해 자동 식별·연동합니다:
    1. Body Payload의 `user_email` 또는 `submitted_email_or_id` 필드 기반 DB `User` 검색
    2. Body Payload의 `mac_or_serial` 필드 기반 타깃 개인 기기(`Device`) 검색 및 소유 `User` 매핑
    3. Request Header (`X-User-Email`, `X-Target-User-Id` 등) 기반 DB `User` 검색 (모바일/웹 접속 탐지)

### 5) 캠페인(`Campaign`) = 피싱 작전 컨테이너 (훈련 메일 자체가 아님)

- **캠페인은 개별 피싱 메일이 아니라, 피싱 메일들을 지휘·통제하는 컨테이너(작전)**입니다. 미끼 피싱 템플릿 + 대상 부서를 묶어 생성하고, 실행(Launch) 시 대상 임직원 전원에게 토큰 포함 피싱 메일을 일괄 발송합니다.
- **미끼 템플릿**: 캠페인의 `template_code`는 피싱 이메일 템플릿 ID(`security_notice` 등)입니다. 별도의 "campaign 전용 템플릿"은 **무통보 방식으로 폐지**되어 템플릿 파일·landing 경로·관련 Enum이 모두 제거되었고, 피싱 템플릿 3종만 존재합니다.
- **대상 지정(target_type)**: 캠페인 생성 시 `target_type`으로 대상을 지정합니다 — `all`(전 직원) / `departments`(부서명 다중, `target_refs`) / `users`(User.id 다중, `target_refs`). 실행 시 해당 대상에게만 발송됩니다. `target_department`는 사람이 읽는 요약 문자열입니다.
- **실제 발송은 캠페인에서만**: 임직원 대상 실제 발송은 캠페인 실행으로만 수행합니다. `MAILTRAP_API_TOKEN` 미설정 시 캠페인 실행은 400으로 **차단**됩니다(`is_mailtrap_configured`).
- **미끼 템플릿 미리보기**: `/phishing/preview`는 **실제 발송 없는 미리보기 전용**입니다. 수신 대상/이메일 입력·관리자 개념이 없으며(관련 `User.is_admin` 필드도 제거됨), 성명·제목 입력 시 미리보기에 즉시 반영됩니다.
- **발송 메일 목록 & 실시간 터미널**: 캠페인으로 발송된 메일은 `/campaigns/sent`(캠페인 발송 메일) 탭에서 조회합니다 — `GET /api/v1/emails/dispatches?campaign_only=true`. 이 페이지 하단의 **실시간 수집 이벤트 터미널**(SSE)이 개봉/클릭/제출 이벤트를 실시간 표시합니다.
- **UI 구성**: 사이드바 "피싱 훈련 (Simulations)" 그룹 하위에 `캠페인 관리(/campaigns)`, `캠페인 발송 메일(/campaigns/sent)`, `미끼 템플릿 미리보기(/phishing/preview)` 탭을 둡니다. 캠페인 생성 시 부서/직원 대상은 검색형 콤보박스(칩 표시)로 선택합니다.
- **타깃 1건 = 발송 피싱 메일 1통**: 별도 `Campaign_Target` 테이블 없이 **`EmailDispatch`에 `campaign_id`(FK, nullable)**를 두어 타깃을 표현합니다. 캠페인 외 발송(API 직접 호출 등)은 `campaign_id=NULL`.
- **이벤트 연동**: `email_token` 기반 이벤트(개봉/클릭/폼제출/신고)는 소속 `EmailDispatch`→`campaign_id`를 찾아 `EventLog.campaign_id`에 연결되어 캠페인별 통계(열람률/클릭률/제출률)의 기준점이 됩니다.
- **라이프사이클(지각 이벤트)**: 캠페인이 `completed`이거나 `ended_at`을 지난 뒤 수신된 이벤트는 `payload_details.late_event=True`로 기록되며 **캠페인 통계와 사용자 점수 집계에서 모두 제외**됩니다.
- **주요 API**: `POST /api/v1/campaigns/{id}/launch`(일괄 발송·RUNNING 전환), `GET /api/v1/campaigns/{id}/stats`(지표 조회). 목록 조회(`GET /api/v1/campaigns/`) 응답에는 캠페인별 `metrics`가 포함됩니다.

---

## 5. 실행 및 테스트 가이드 (Execution & Testing)

### 1) 개발 서버 실행

```bash
# 가상환경 활성화
source venv/bin/activate

# Uvicorn 서버 실행 (포트 8000)
uvicorn app.main:app --reload --port 8000
```

- 대시보드 접속: `http://localhost:8000/dashboard`
- API Reference 접속: `http://localhost:8000/scalar`

### 2) 자동화 테스트 실행 (Pytest)

```bash
./venv/bin/pytest
```

- 모든 테스트는 AsyncSession 및 테스트 전용 DB 스키마 재생성을 통해 격리 동작합니다.

---

## 6. 에이전트 수정 및 기여 유의사항 (Agent Checklist)

1. **언어 규정**: 아티팩트(`task.md`, `implementation_plan.md`, `walkthrough.md`) 및 응답 작성 시 항상 **한국어**로 작성합니다.
2. **코드 변경 후 검증**: 백엔드 또는 프론트엔드 변경 후에는 반드시 `./venv/bin/pytest` 실행을 통해 회귀 오류가 없음을 확인합니다.
3. **URL Hash 라우팅 유지**: 대시보드 탭 전환 시 `window.location.hash` (`#overview`, `#users`, `#equipments`, `#simulator`)를 유지하여 페이지 새로고침 시 탭 상태가 보존되도록 구현합니다.
4. **UI 테마 시독성 유지**: 다크 모드 Select 박스 드롭다운 옵션 등 모든 UI 요소의 글자색과 배경색 가시성을 보장합니다.
