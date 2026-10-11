# RansomGuard - Security Awareness Training Center Server

사내 보안 인식 훈련(SAT: Security Awareness Training) 센터 서버 프로젝트입니다.
훈련용 이메일·QR·USB 드롭·러버더키·악성 Wi-Fi 등 다각도의 위험 행위를 수집·분석하고, 임직원별 보안 인식 점수와 캠페인 통계를 관리하는 플랫폼입니다.

## 주요 기능

- **이메일 개봉/클릭 수집**: 메일 제공자 프리페치로 인한 오탐을 피하기 위해 **웹훅이 아닌 landing/result-view 실제 접속**으로 개봉(`email_open`)·클릭(`link_click`)을 집계
- **폼 입력 수집 (Form Submission)**: 모의 로그인 폼 제출 로깅 (**패스워드는 앞 2자리만 남기고 마스킹**)
- **QR 코드 스캔 (`qr_scan`)**: 홍보 포스터용 QR 발급 → 랜딩 접속 수집, 폼 제출 시 동일 IP 기준으로 스캔을 해당 사용자에게 소급 귀속
- **USB 드롭 (`usb_drop`) / 러버더키 (`ducky_beacon`)**: 배포용 단일 HTML(USB 드롭)·비콘 수신. **등록된 훈련 장비만** 수집하며 장비 유형에 따라 이벤트 타입 분리
- **악성 Wi-Fi 접속 (`wifi_connect`)**: 로그 AP/Wi-Fi Pineapple 접속 탐지
- **보안 인식 점수**: 기준 0점에서 행위별 가·감점(상·하한 없음), 종료 캠페인의 지각 이벤트·시뮬레이션은 집계 제외
- **훈련 캠페인**: 이메일 템플릿 + 대상(전체/부서/직원)을 묶어 일괄 발송, 캠페인별 열람/클릭/제출률 통계
- **모던 대시보드**: KPI·차트·실시간 이벤트 피드(SSE + 무한 스크롤), 사용자/캠페인/발송메일/QR/장비별 이벤트 로그 모달

## 기술 스택

- **Language**: Python 3.11+
- **Framework**: FastAPI (Async)
- **Database**: SQLAlchemy 2.0 (AsyncIO) + `aiosqlite` (SQLite)
- **Validation**: Pydantic v2
- **Frontend**: Jinja2 + Vanilla JS + Custom CSS(글래스모피즘) + Chart.js

## 실행 방법

```bash
# 1. 가상환경 생성 및 활성화
python3 -m venv venv
source venv/bin/activate

# 2. 의존성 설치
pip install -Ur requirements.txt

# 3. 환경 변수 설정
cp .env.example .env

# 4. 개발 서버 실행
uvicorn app.main:app --reload --port 8000
```

API 문서는 아래 링크에서 확인할 수 있습니다.

- <http://localhost:8000/swagger>
- <http://localhost:8000/redoc>
- <http://localhost:8000/scalar>
