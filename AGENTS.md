# AGENTS.md - RansomGuard SAT Center Developer & Agent Guide

이 문서는 **RansomGuard Security Awareness Training (SAT) Center** 코드베이스에서 개발 및 유지보수를 수행하는 에이전트 및 개발자를 위한 아키텍처, 핵심 규정, 데이터 모델 및 가이드라인을 정의합니다.

---

## 1. 프로젝트 개요 (Overview)

RansomGuard SAT Center는 사내 임직원의 보안 인식 훈련을 종합 관리하고 수집하는 플랫폼입니다.
이메일 개봉(`email_open`), 메일 내 링크 클릭(`link_click`), QR 코드 스캔(`qr_scan`), 로그인 폼 제출(`form_submit`), USB 러버더키 비콘(`ducky_beacon`), USB 드롭 파일 열람(`usb_drop`), 악성 Wi-Fi 접속(`wifi_connect`), 스팸 신고(`spam_complaint`) 등 다각도의 위험/대응 행위를 수집하는 백엔드(FastAPI)와 글래스모피즘 모던 대시보드 UI를 제공합니다.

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
│   │       ├── equipments.py   # 최상위 공유 훈련 전용 장비 API (device_token 자동 발급)
│   │       ├── tracking.py     # 위험 행위 트래킹 API (/submit, /beacon, /wifi)
│   │       ├── stats.py        # KPI 통계 + 이벤트 피드 조회 (user_id/campaign_id/token/equipment_id 필터, before_id 커서)
│   │       ├── campaigns.py    # 훈련 캠페인 관리 API
│   │       ├── emails.py       # 이메일 템플릿 미리보기/발송 이력(dispatches, before_id 커서)
│   │       ├── webhooks.py     # Mailtrap 웹훅 (spam/unsubscribe/배송상태만 기록; open/click은 무시)
│   │       ├── qr.py           # QR 포스터/랜딩 토큰 발급·로그 API
│   │       ├── usb.py          # USB 드롭 단일 HTML 미리보기/다운로드 API
│   │       └── router.py       # API v1 통합 라우터
│   ├── core/
│   │   ├── config.py       # 환경 설정 (Settings, BASE_URL 등)
│   │   ├── database.py     # Async Engine & SessionMaker
│   │   ├── security.py     # 토큰 생성/비밀번호·이메일 마스킹/클라이언트 IP 추출
│   │   ├── events.py       # SSE 브로드캐스터 (stats_broadcaster)
│   │   ├── mailer.py       # 이메일 템플릿 렌더(TIME/LOCATION 랜덤 주입)·발송, PREVIEW_EMAIL_TOKEN
│   │   ├── landing.py      # 랜딩 페이지 정의/라벨
│   │   ├── posters.py      # QR 홍보 포스터 정의
│   │   ├── usb.py          # USB 드롭 단일 템플릿 렌더(파일명→제목, 토큰/주소 주입)
│   │   └── seed.py         # 초기 시드 데이터 (10명 임직원, 관리자 등록 훈련장비 등)
│   ├── models/
│   │   ├── user.py         # User, Department ORM (security_score 기본 0)
│   │   ├── device.py       # Device (개인/업무용 기기) ORM
│   │   ├── equipment.py    # TrainingEquipment (device_token unique + 장비유형) ORM
│   │   ├── event_log.py    # EventLog (EventType enum 포함, timestamp=서버 로컬시각) ORM
│   │   ├── email_dispatch.py # EmailDispatch (email_token↔수신자↔campaign) ORM
│   │   ├── qr_code.py      # QrCode (QR 발급 토큰/포스터/랜딩) ORM
│   │   └── campaign.py     # Campaign, MailTemplate ORM
│   ├── schemas/            # user/device/equipment/tracking/campaign/email Pydantic 스키마
│   ├── static/
│   │   ├── css/dashboard.css   # 다크 글래스모피즘 테마
│   │   └── js/dashboard.js     # 대시보드 로직 (다중 페이지 라우팅, SSE, 무한스크롤, 이벤트 로그 모달)
│   ├── templates/
│   │   ├── dashboard.html          # 종합 현황(KPI·차트·최근 이벤트 피드[SSE+무한스크롤])
│   │   ├── campaigns.html          # 캠페인 관리
│   │   ├── campaign_dispatches.html # 캠페인 발송 메일 목록(무한스크롤)
│   │   ├── email_preview.html      # 이메일 템플릿 미리보기 (발송 없음)
│   │   ├── qr.html                 # QR 생성/로그
│   │   ├── usb_preview.html        # USB 드롭 미끼 파일 미리보기/다운로드
│   │   ├── base.html               # 공통 레이아웃/사이드바 + 공통 이벤트 로그 모달
│   │   ├── modals/                 # 사용자/기기/장비/캠페인 추가·수정 모달
│   │   ├── landing/                # 모의 로그인 랜딩 (naver_login.html 등)
│   │   ├── emails/                 # 훈련용 이메일 템플릿 (naver_new_env_login, kakao_password_changed)
│   │   ├── posters/                # QR 홍보 포스터 (_base_poster.html 상속)
│   │   ├── scripts/                # 랜딩 공용 스크립트 (form_submit.html 등)
│   │   ├── usb/                    # USB 드롭 배포용 단일 HTML (usb_drop.html)
│   │   └── result_view.html        # 최종 결과(훈련 안내) 페이지
│   └── main.py             # FastAPI App 엔트리포인트 및 페이지 라우트
├── tests/                  # pytest (test_tracking.py, test_campaigns.py, test_webhooks.py 등)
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
- **미리보기 토큰은 강제 시뮬레이션**: 이메일 템플릿 미리보기 토큰(`PREVIEW_EMAIL_TOKEN = "preview_sample_token"`, `app.core.mailer`)으로 들어온 landing/폼 제출은 payload 값과 무관하게 `is_simulation=True`로 분리 기록되어 실제 통계/점수를 오염시키지 않습니다. USB 드롭 미리보기는 비콘 자체를 보내지 않습니다(`beacon_enabled=false`).

### 3) 민감정보 마스킹 (Security Compliance)

- 폼 비밀번호 제출 트래킹 (`/track/submit`) 시 입력된 비밀번호는 **절대 평문 저장금지**.
- `app.core.security.mask_sensitive_data()` 함수를 통해 앞 2자리만 남기고 모두 `*`로 마스킹(`Su****************`)하여 저장.

### 4) HTTP 트래킹 비콘 및 유형별 전용 Body 규정

- **POST 전용 트래킹 엔드포인트 (3종)** — 공통 Base DTO(`TrackingPayloadBase`: `token`, `is_simulation`) 상속:
  - `POST /api/v1/track/submit`: `FormSubmitPayload` (`token`, `is_simulation`, 선택적 `user_email`, `submitted_email_or_id`, `submitted_password`) → `FORM_SUBMIT`
  - `POST /api/v1/track/beacon`: `DuckyBeaconPayload` (`token`, `is_simulation`, 선택적 `mac_or_serial`, `user_email`) → 장비 유형에 따라 `DUCKY_BEACON`(러버더키) 또는 `USB_DROP`(USB 드롭)
  - `POST /api/v1/track/wifi`: `WifiConnectPayload` (`token`, `is_simulation`, 선택적 `mac_or_serial`, `user_email`, `ssid`, `bssid`) → `WIFI_CONNECT`
  - 개봉/클릭은 별도 track 엔드포인트가 없습니다. **개봉·클릭·QR 스캔은 landing/result-view 접속으로만** 집계합니다(아래 7항).
- **러버더키/USB 비콘은 "등록된 훈련 장비"만 수집**:
  - `/track/beacon`은 `token`이 등록된 `TrainingEquipment`(`device_token` 또는 `serial_number`)와 일치할 때만 기록합니다. 미등록/토큰 없음 → `{"status":"ignored","recorded":false,"reason":"unregistered_equipment"}` 반환(기록 안 함). **단, 시뮬레이터 핑(`is_simulation=True`)은 예외로 허용**합니다.
  - 장비 유형별 이벤트 타입 분리: `equipment_type == usb_drop` → `USB_DROP`, 그 외(러버더키/기타) → `DUCKY_BEACON`. `payload_details.equipment_type`에 실제 유형을 기록합니다.
  - 참고: `form_submit`/`wifi`는 이메일(`email_token`)·QR(`qr_...`)·토큰리스 등도 받아야 하므로 등록 장비 제한을 걸지 않습니다.
- **다중 탐지 체인 기반 대상 사용자(임직원) 조율**:
  - 사용자 식별은 `token`에 의존하지 않으며, 다음 탐지 체인으로 자동 식별·연동합니다:
    1. `email_token`(EmailDispatch) → 대상 사용자 매핑
    2. Body의 `user_email` 또는 `submitted_email_or_id` 기반 DB `User` 검색
    3. Body의 `mac_or_serial` 기반 타깃 개인 기기(`Device`) 소유 `User` 매핑
    4. Request Header (`X-User-Email`, `X-Target-User-Id` 등) 기반 DB `User` 검색
- **과거 이벤트 소급 연동(backfill)**: 사용자/기기/장비를 **나중에 등록**하면 이메일·MAC/시리얼·장비 토큰이 일치하는 과거 미등록 이벤트를 소급 연동(사용자 점수 재계산, 장비명 보정)합니다(`app.services.backfill_service`).

### 5) 캠페인(`Campaign`) = 훈련 작전 컨테이너 (훈련 메일 자체가 아님)

- **캠페인은 개별 메일이 아니라, 메일들을 지휘·통제하는 컨테이너(작전)**입니다. 이메일 템플릿 + 대상 부서를 묶어 생성하고, 실행(Launch) 시 대상 임직원 전원에게 토큰 포함 훈련용 이메일을 일괄 발송합니다.
- **이메일 템플릿**: 캠페인의 `template_code`는 이메일 템플릿 ID입니다. 현재 `naver_new_env_login`(네이버 새 환경 로그인), `kakao_password_changed`(카카오 비밀번호 변경) 2종이 있으며 `app.core.mailer.AVAILABLE_TEMPLATES`로 관리됩니다. 렌더 시 수신자명·시각(`TIME`)과 함께 **위치(`LOCATION`)가 렌더마다 랜덤 주입**됩니다.
- **대상 지정(target_type)**: 캠페인 생성 시 `target_type`으로 대상을 지정합니다 — `all`(전 직원) / `departments`(부서명 다중, `target_refs`) / `users`(User.id 다중, `target_refs`). 실행 시 해당 대상에게만 발송됩니다. `target_department`는 사람이 읽는 요약 문자열입니다.
- **실제 발송은 캠페인에서만**: 임직원 대상 실제 발송은 캠페인 실행으로만 수행합니다. `MAILTRAP_API_TOKEN` 미설정 시 캠페인 실행은 400으로 **차단**됩니다(`is_mailtrap_configured`).
- **이메일 템플릿 미리보기**: `/emails/preview`는 **실제 발송 없는 미리보기 전용**입니다. 작성된 템플릿을 실제 메일로 전송했을 때 어떤 화면으로 보이는지 미리 확인하기 위해 사용됩니다.
- **발송 메일 목록**: 캠페인으로 발송된 메일은 `/campaigns/sent` 탭에서 조회합니다 — `GET /api/v1/emails/dispatches?campaign_only=true` (무한 스크롤 `before_id` 커서). 메일 토큰 클릭 시 해당 메일의 관련 이벤트 로그 모달이 열립니다.
- **실시간 수집 이벤트**: 과거 전용 터미널은 제거되었고, **종합 현황(`/dashboard`)의 "최근 감지 이벤트 피드"**가 SSE(`/api/v1/stats/stream`) 실시간 수신 + 아래로 스크롤 시 과거 이력 무한 로드(`before_id`)를 담당합니다.
- **UI 구성**: 사이드바 "피싱 훈련" 그룹 하위에 `캠페인 관리(/campaigns)`, `캠페인 발송 메일(/campaigns/sent)`, `템플릿 미리보기(/emails/preview)`, `QR 코드 생성(/qr)`, `USB 드롭 템플릿(/usb)` 탭을 둡니다. 캠페인 생성 시 부서/직원 대상은 검색형 콤보박스(칩 표시)로 선택합니다.
- **타깃 1건 = 발송 메일 1통**: 별도 `Campaign_Target` 테이블 없이 **`EmailDispatch`에 `campaign_id`(FK, nullable)**를 두어 타깃을 표현합니다. 캠페인 외 발송(API 직접 호출 등)은 `campaign_id=NULL`.
- **이벤트 연동**: `email_token` 기반 이벤트(개봉/클릭/폼제출/신고)는 소속 `EmailDispatch`→`campaign_id`를 찾아 `EventLog.campaign_id`에 연결되어 캠페인별 통계(열람률/클릭률/제출률)의 기준점이 됩니다.
- **라이프사이클(지각 이벤트)**: 캠페인이 `completed`이거나 `ended_at`을 지난 뒤 수신된 이벤트는 `payload_details.late_event=True`로 기록되며 **캠페인 통계와 사용자 점수 집계에서 모두 제외**됩니다.
- **주요 API**: `POST /api/v1/campaigns/{id}/launch`(일괄 발송·RUNNING 전환), `GET /api/v1/campaigns/{id}/stats`(지표 조회). 목록 조회(`GET /api/v1/campaigns/`) 응답에는 캠페인별 `metrics`가 포함됩니다.

### 6) 이벤트 타입(`EventType`) 및 점수 모델

- **이벤트 타입**: `email_open`, `link_click`, `qr_scan`, `form_submit`, `ducky_beacon`, `usb_drop`, `wifi_connect`, `spam_complaint`, `unsubscribe`.
- **점수 모델** (`app.core`/`app.services.score_service`): 기준 점수 `BASE_SCORE = 0`(중립), **상·하한 없음**. 부호가 성향을 나타냄(음수=위험, 양수=우수). `(token, event_type)`별 **최초 1회만** 반영, 시뮬레이션·지각(`late_event`) 이벤트는 제외.
  - 가·감점: `email_open -10`, `link_click -25`, `qr_scan -25`, `wifi_connect -30`, `ducky_beacon -40`, `usb_drop -40`, `form_submit -50`, `spam_complaint +20`, `unsubscribe 0`.
- **중복 누적 방지(멱등)**: `email_open`/`link_click`/`form_submit`은 `(token[, user_id])` 기준으로 **최초 1건만** 기록합니다. 러버더키/USB 비콘은 "등록 장비만" 수집으로 노이즈를 차단합니다.
- **타임스탬프**: 모든 `EventLog.timestamp`는 **서버 로컬 시각**(`datetime.now`, 운영 `TZ=Asia/Seoul`) 기준입니다(UTC 혼용 제거). 한 흐름 내 순서는 **개봉 < 클릭 < 폼제출**이 되도록 명시 타임스탬프로 보정합니다.

### 7) 개봉/클릭/QR 스캔 탐지 (웹훅 미사용)

- **개봉(`email_open`)·클릭(`link_click`)은 landing/result-view 실제 접속으로만 집계**합니다. Gmail 등 메일 제공자의 사전 프리페치로 거짓 개봉이 들어오는 것을 막기 위해 **Mailtrap open/click 웹훅은 무시**합니다(웹훅은 `spam`/`unsubscribe`/배송상태만 처리).
- **클릭은 개봉을 전제**하므로 landing 접속 시 `LINK_CLICK` + `EMAIL_OPEN`을 함께(멱등) 기록합니다.
- **result-view 직접 접근**: 메일이 landing을 거치지 않고 `/result-view?email_token=...&tracks=...`로 올 경우, result-view가 `tracks`(mail_open/mail_click/form_submit)의 미기록 이벤트를 해당 사용자로 멱등 기록합니다.
- **QR 스캔(`qr_scan`)**: QR은 포스터 공유 토큰(`qr_...`)이라 scan 시점엔 사용자 특정 불가 → landing 접속 시 `QR_SCAN`(user_id=None)으로 기록하고, 이후 같은 토큰으로 폼 제출이 들어와 사용자가 식별되면 **동일 IP의 미귀속 QR_SCAN**을 그 사용자에게 소급 귀속합니다(`app.services.qr_service.attribute_qr_scan_to_user`).

### 8) QR 포스터 · USB 드롭 · 이벤트 로그 모달 · 무한 스크롤

- **QR 포스터/랜딩**: `/qr`에서 홍보 포스터(`templates/posters/*.html`, 공통 `_base_poster.html` 상속: naver-sso/kakao-sso/wifi-event)에 QR 전용 토큰(`qr_...`)을 담아 발급합니다. 랜딩 접속 URL은 `/landing/<page>?tracks=qr_scan&token=qr_...`.
- **USB 드롭 템플릿**: `/usb`에서 **단일 자기완결형 HTML**(`templates/usb/usb_drop.html`)을 미리보고, 저장 파일명(미끼)과 **등록된 USB 드롭 장비(device_token)**를 선택해 완성본을 내려받습니다. 센터 주소는 서버 `BASE_URL` 주입, 문서 제목은 파일명에서 유도. 파일을 여는 순간 `/track/beacon`으로 비콘 전송(미리보기는 미전송). API: `GET /api/v1/usb/preview`, `GET /api/v1/usb/download`.
- **이벤트 로그 모달**: 사용자 점수 배지 / 캠페인 카드 / 발송 메일 토큰 / QR 로그 토큰 / 장비 카드에서 관련 이벤트만 모달로 조회합니다. `GET /api/v1/stats/events`가 `user_id` / `campaign_id` / `token` / `equipment_id`(장비의 device_token·serial 모두 매칭) 필터를 지원합니다.
- **무한 스크롤(`before_id` 커서)**: 최근 이벤트 피드, 발송 메일 목록, QR 로그가 `before_id` 커서로 과거 이력을 이어서 로드합니다(`/stats/events`, `/emails/dispatches`, `/qr/`).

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
3. **다중 페이지 라우팅**: 대시보드는 경로 기반 다중 페이지(`/dashboard`, `/users`, `/equipments`, `/campaigns`, `/campaigns/sent`, `/emails/preview`, `/qr`, `/usb`, `/simulator`)로 동작합니다. `dashboard.js`는 `window.location.pathname`으로 페이지별 초기 로더를 분기하므로, 새 페이지 추가 시 라우트·사이드바(`base.html`)·JS 분기를 함께 갱신합니다.
4. **UI 테마 시독성 유지**: 다크 모드 Select 박스 드롭다운 옵션 등 모든 UI 요소의 글자색과 배경색 가시성을 보장합니다.
5. **이벤트 수집 정책 유의**: 개봉/클릭은 웹훅이 아닌 접속 기반 집계, 러버더키/USB 비콘은 등록 장비만 수집, 타임스탬프는 서버 로컬 시각이라는 규정(4항·6·7항)을 깨지 않도록 주의합니다.
