# RansomGuard - Security Awareness Training Center Server

사내 보안 인식 훈련(SAT: Security Awareness Training) 센터 서버 프로젝트입니다.
훈련용 이메일, 웹 폼, 러버더키(Rubber Ducky) 및 USB 훈련 디바이스의 비콘 수신 및 위험 행위 로깅/분석 플랫폼 역할을 담당합니다.

## 주요 기능

- **이메일 트래킹 (Mail Open)**: Mailtrap 기반 메일 개봉 여부 수집
- **클릭 추적 (Click Tracker)**: 메일 내 링크 클릭 수집 및 로그인 폼으로 이동
- **폼 입력 수집 (Form Submission)**: 로그인 폼 제출 시도 로깅 (**패스워드는 식별 마스킹**)
- **러버더키/USB 비콘 (Rubber Ducky Beacon)**: USB 드롭 훈련 실행 시 호스트 정보 수집 API
- **훈련 관리 & 통계 API**: 부서/직원별 위험 지수 및 훈련 대시보드 API
- **오픈된 WIFI 연결**: 안전하지 않은 와이파이 연결 시 로깅
- **QR Code 스캔**: QR을 통해 로그인 폼 페이지로 이동 or 와이파이 자동 연결

## 기술 스택

- **Language**: Python 3.11+
- **Framework**: FastAPI (Async)
- **Database**: SQLAlchemy 2.0 (AsyncIO) + SQLite / PostgreSQL
- **Validation**: Pydantic v2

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
