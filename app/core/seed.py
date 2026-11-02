from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.models.user import User, Department
from app.models.device import Device, DeviceType
from app.models.equipment import TrainingEquipment, EquipmentType
from app.models.campaign import MailTemplate
from app.models.event_log import EventLog, EventType
from app.models.form_submit_log import FormSubmitLog
from app.models.nfc_card import NfcCard
from app.core.security import generate_tracking_token, mask_sensitive_data, hash_password
from datetime import datetime, timedelta

# 시드(데모) 사용자 공통 임시 비밀번호 — 최초 로그인 시 변경 강제됨
SEED_TEMP_PASSWORD = "Welcome123!"


async def seed_initial_data(db: AsyncSession):
    """
    초기 시드 데이터 생성 (임시 사용자 10명, 훈련 장비, 이메일 템플릿, 메일 내 링크 클릭/러버더키 수집 이벤트)
    """
    # 1. 사용자 수 확인 (이미 데이터가 있으면 스킵)
    user_count = (await db.execute(select(func.count(User.id)).where(User.is_admin.is_(False)))).scalar() or 0
    if user_count > 0:
        return

    # 2. 부서 생성
    departments = {
        "정보보안팀": Department(name="정보보안팀", description="사내 정보보안 및 SAT 훈련 전담 부서"),
        "인사팀": Department(name="인사팀", description="인사 관리 및 연봉정산"),
        "개발1팀": Department(name="개발1팀", description="백엔드/플랫폼 개발"),
        "재무회계팀": Department(name="재무회계팀", description="재무 및 회계 전담"),
        "마케팅팀": Department(name="마케팅팀", description="브랜드 마케팅"),
        "영업본부": Department(name="영업본부", description="국내외 솔루션 영업"),
        "고객지원팀": Department(name="고객지원팀", description="고객 CS 및 지원"),
        "개발2팀": Department(name="개발2팀", description="모바일/클라이언트 개발"),
        "경영지원팀": Department(name="경영지원팀", description="총무 및 경영지원")
    }
    for dept in departments.values():
        db.add(dept)
    await db.flush()

    # 3. 10명의 임시 사용자 등록 (1번 관리자 + 9명 직원)
    users_data = [
        {"name": "김보안 (관리자)", "email": "admin.kim@company.com", "position": "정보보안 팀장", "dept": "정보보안팀"},
        {"name": "홍길동", "email": "gildong.hong@company.com", "position": "보안 수석연구원", "dept": "정보보안팀"},
        {"name": "이영희", "email": "younghee.lee@company.com", "position": "인사팀 과장", "dept": "인사팀"},
        {"name": "김철수", "email": "chulsoo.kim@company.com", "position": "선임 개발자", "dept": "개발1팀"},
        {"name": "박민수", "email": "minsu.park@company.com", "position": "재무팀 차장", "dept": "재무회계팀"},
        {"name": "최유진", "email": "yujin.choi@company.com", "position": "마케팅 대리", "dept": "마케팅팀"},
        {"name": "정우성", "email": "woosung.jung@company.com", "position": "영업 부장", "dept": "영업본부"},
        {"name": "강지민", "email": "jimin.kang@company.com", "position": "CS 사원", "dept": "고객지원팀"},
        {"name": "윤서준", "email": "seojun.yoon@company.com", "position": "개발2팀 팀장", "dept": "개발2팀"},
        {"name": "한소희", "email": "sohee.han@company.com", "position": "경영지원 대리", "dept": "경영지원팀"}
    ]

    created_users = []
    for u_info in users_data:
        dept_obj = departments.get(u_info["dept"])
        user = User(
            name=u_info["name"],
            email=u_info["email"],
            position=u_info["position"],
            department_id=dept_obj.id if dept_obj else None,
            password_hash=hash_password(SEED_TEMP_PASSWORD),
            temp_password=SEED_TEMP_PASSWORD,
        )
        db.add(user)
        created_users.append(user)
    await db.flush()

    admin_user = created_users[0]  # 김보안 (관리자)

    # 4. 사용자별 개인/업무용 기기 생성
    sample_devices = [
        (created_users[0], "김보안 관제용 PC", DeviceType.PC, "Windows 11 Enterprise", "AA:BB:CC:DD:EE:01", "SN-ADMIN-PC-01", "192.168.1.10", "fe80::10"),
        (created_users[0], "김보안 업무용 맥북", DeviceType.LAPTOP, "macOS Sonoma", "C0:2D:E4:11:22:33", "MAC-ADMIN-MBP", "192.168.1.11", "fe80::11"),
        (created_users[1], "홍길동 연구용 PC", DeviceType.PC, "Ubuntu 22.04 LTS", "00:11:22:33:44:55", "MAC-HONG-PC", "192.168.1.45", "fe80::45"),
        (created_users[1], "홍길동 아이폰 15", DeviceType.MOBILE, "iOS 17.4", "F8:E0:79:88:99:00", "MAC-HONG-IPHONE", "192.168.1.46", "fe80::46"),
        (created_users[2], "이영희 업무용 랩탑", DeviceType.LAPTOP, "Windows 11 Pro", "12:34:56:78:90:AB", "MAC-LEE-LAPTOP", "192.168.1.88", "fe80::88"),
        (created_users[3], "김철수 개발용 랩탑", DeviceType.LAPTOP, "macOS Sonoma", "A1:B2:C3:D4:E5:F6", "MAC-CHULSOO-DEV", "192.168.1.102", "fe80::102"),
        (created_users[4], "박민수 재무 PC", DeviceType.PC, "Windows 11 Pro", "E4:F5:67:89:AB:CD", "MAC-MINSU-PC", "192.168.1.115", "fe80::115"),
        (created_users[6], "정우성 영업 갤럭시", DeviceType.MOBILE, "Android 14", "3C:52:A1:B2:C3:D4", "MAC-WOOSUNG-GALAXY", "192.168.1.130", "fe80::130")
    ]
    for user, dev_name, dev_type, os_info, mac_addr, serial_num, ip4, ip6 in sample_devices:
        device = Device(
            user_id=user.id,
            device_name=dev_name,
            device_type=dev_type,
            os_info=os_info,
            mac_address=mac_addr,
            serial_number=serial_num,
            ipv4_address=ip4,
            ipv6_address=ip6,
            device_token=f"dev_{generate_tracking_token(16)}"
        )
        db.add(device)

    # 5. 최상위 훈련 전용 장비 (관리자 김보안 등록)
    equipments = [
        TrainingEquipment(
            equipment_name="보안팀 훈련용 러버더키 1호",
            equipment_type=EquipmentType.RUBBER_DUCKY,
            serial_number="RD-2026-001",
            description="관리자(김보안) 등록 - 사내 USB 드롭 훈련용 타겟 페이로드 수신 디바이스",
            created_by_user_id=admin_user.id,
            device_token=f"eq_{generate_tracking_token(16)}"
        ),
        TrainingEquipment(
            equipment_name="보안팀 훈련용 러버더키 2호",
            equipment_type=EquipmentType.RUBBER_DUCKY,
            serial_number="RD-2026-002",
            description="관리자(김보안) 등록 - 2분기 임직원 USB 점검 훈련용 러버더키",
            created_by_user_id=admin_user.id,
            device_token=f"eq_{generate_tracking_token(16)}"
        ),
        TrainingEquipment(
            equipment_name="2026 3분기 USB 드롭 훈련 디바이스",
            equipment_type=EquipmentType.USB_DROP,
            serial_number="USB-2026-A",
            description="관리자(김보안) 등록 - 탕비실/휴게실 무작위 투척 훈련용 더미 USB",
            created_by_user_id=admin_user.id,
            device_token=f"eq_{generate_tracking_token(16)}"
        ),
        TrainingEquipment(
            equipment_name="무선 보안점검용 Wi-Fi Pineapple",
            equipment_type=EquipmentType.WIFI_PINEAPPLE,
            serial_number="WP-2026-X",
            description="관리자(김보안) 등록 - 사내 무선 AP 보안 인식 점검 훈련 장비",
            created_by_user_id=admin_user.id,
            device_token=f"eq_{generate_tracking_token(16)}"
        ),
        TrainingEquipment(
            equipment_name="임원 사원증 (NFC 디지털 명함)",
            equipment_type=EquipmentType.NFC_CARD,
            serial_number="NFC-2026-CARD",
            description="관리자(김보안) 등록 - 사내 임직원 및 외부 미팅용 모던 NFC 디지털 명함",
            created_by_user_id=admin_user.id,
            device_token="eq_nfc_sample_card"
        )
    ]
    for eq in equipments:
        db.add(eq)
    await db.flush()

    # 5-1. 초기 샘플 NFC 디지털 명함 프로필 등록
    sample_nfc_card = NfcCard(
        card_title="김보안 팀장 공식 디지털 명함",
        equipment_id=equipments[4].id,
        device_token="eq_nfc_sample_card",
        name="김보안",
        english_name="Boan Kim",
        company="RansomGuard",
        department="사이버보안연구소 / 침해대응팀",
        position="정보보안 팀장 / CISO",
        phone="010-9876-5432",
        email="admin.kim@company.com",
        address="서울특별시 강남구 테헤란로 123 15층",
        photo_url="https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=800&q=80",
        bio="선제적 보안 인식 혁신과 능동형 위협 대응 체계를 구축합니다.",
        theme_color="#38bdf8",
        custom_links=[
            {"label": "GitHub", "icon": "fa-brands fa-github", "url": "https://github.com"},
            {"label": "LinkedIn", "icon": "fa-brands fa-linkedin", "url": "https://linkedin.com"},
            {"label": "회사 웹사이트", "icon": "fa-solid fa-globe", "url": "http://localhost:8000"}
        ]
    )
    db.add(sample_nfc_card)

    # 6. 이메일 템플릿 (관리자 등록)
    mail_templates = [
        MailTemplate(
            title="[관리자 등록] 긴급 사내 계정 보안 재인증 요청",
            subject="[긴급] 사내 계정 보안 인증 및 패스워드 재설정 요청",
            sender_name="정보보안팀 (김보안 팀장)",
            sender_email="security-notice@company.com",
            body_html="<h1>계정 보안 재인증</h1>"
        ),
        MailTemplate(
            title="[관리자 등록] 국세청 전자세금계산서 템플릿",
            subject="[국세청] 2026년 3분기 전자세금계산서 도달 안내",
            sender_name="국세청 홈택스",
            sender_email="hometax-admin@company-notice.com",
            body_html="<h1>세금계산서 도달</h1>"
        )
    ]
    for tmpl in mail_templates:
        db.add(tmpl)

    await db.flush()

    # 7. 이메일 클릭 및 러버더키 USB 비콘 수집 임시 이벤트 데이터 (EventLog)
    now = datetime.now()

    sample_events = [
        # (1) 이메일 개봉 (EMAIL_OPEN)
        EventLog(
            event_type=EventType.EMAIL_OPEN,
            token="token_open_01",
            user_id=created_users[1].id, # 홍길동
            ip_address="192.168.1.45",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            payload_details={"email_subject": "[긴급] 사내 계정 보안 인증", "action": "opened"},
            timestamp=now - timedelta(minutes=45)
        ),
        EventLog(
            event_type=EventType.EMAIL_OPEN,
            token="token_open_02",
            user_id=created_users[2].id, # 이영희
            ip_address="192.168.1.88",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            payload_details={"email_subject": "[국세청] 전자세금계산서", "action": "opened"},
            timestamp=now - timedelta(minutes=40)
        ),
        EventLog(
            event_type=EventType.EMAIL_OPEN,
            token="token_open_03",
            user_id=created_users[3].id, # 김철수
            ip_address="192.168.1.102",
            user_agent="Mozilla/5.0 (X11; Linux x86_64)",
            payload_details={"email_subject": "[긴급] 사내 계정 보안 인증", "action": "opened"},
            timestamp=now - timedelta(minutes=30)
        ),

        # (2) 이메일 링크 클릭 (LINK_CLICK - 이메일 내 링크를 클릭함)
        EventLog(
            event_type=EventType.LINK_CLICK,
            token="token_click_01",
            user_id=created_users[1].id, # 홍길동
            ip_address="192.168.1.45",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            payload_details={"clicked_url": "http://fake-sat-center-test.com/login", "user_name": "홍길동"},
            timestamp=now - timedelta(minutes=42)
        ),
        EventLog(
            event_type=EventType.LINK_CLICK,
            token="token_click_02",
            user_id=created_users[2].id, # 이영희 과장
            ip_address="192.168.1.88",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            payload_details={"clicked_url": "http://hometax-fake.com/tax-view", "user_name": "이영희"},
            timestamp=now - timedelta(minutes=38)
        ),
        EventLog(
            event_type=EventType.LINK_CLICK,
            token="token_click_03",
            user_id=created_users[5].id, # 최유진 대리
            ip_address="192.168.1.150",
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)",
            payload_details={"clicked_url": "http://fake-naver-login.com/verify", "user_name": "최유진"},
            timestamp=now - timedelta(minutes=25)
        ),

        # (3) 로그인 폼 비밀번호 제출 (FORM_SUBMIT - 계정 유출 위험 당함; 상세 입력값은 FormSubmitLog에 별도 저장)
        EventLog(
            event_type=EventType.FORM_SUBMIT,
            token="token_form_01",
            user_id=created_users[2].id, # 이영희 과장
            ip_address="192.168.1.88",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            payload_details={
                "user_name": "이영희",
                "user_email": "younghee.lee@company.com",
                "status": "warning_credentials_submitted"
            },
            timestamp=now - timedelta(minutes=36)
        ),
        EventLog(
            event_type=EventType.FORM_SUBMIT,
            token="token_form_02",
            user_id=created_users[5].id, # 최유진 대리
            ip_address="192.168.1.150",
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)",
            payload_details={
                "user_name": "최유진",
                "user_email": "yujin.choi@company.com",
                "status": "warning_credentials_submitted"
            },
            timestamp=now - timedelta(minutes=23)
        ),

        # (4) 훈련용 러버더키 USB 비콘 수신 (DUCKY_BEACON - USB 드롭 훈련에 걸려 PC에 꽂은 직원들!)
        EventLog(
            event_type=EventType.DUCKY_BEACON,
            token="DUCKY_RD_001",
            user_id=created_users[3].id, # 김철수 (선임개발자)
            ip_address="192.168.1.102",
            user_agent="RubberDuckyPayload/v2.1",
            payload_details={
                "hostname": "CHULSOO-DEV-PC",
                "username": "chulsoo.kim",
                "os_info": "Windows 11 Enterprise 64bit",
                "ducky_id": "RD-2026-001 (보안팀 훈련용 러버더키 1호)",
                "action": "usb_payload_executed"
            },
            timestamp=now - timedelta(minutes=18)
        ),
        EventLog(
            event_type=EventType.DUCKY_BEACON,
            token="DUCKY_RD_002",
            user_id=created_users[4].id, # 박민수 (재무차장)
            ip_address="192.168.1.115",
            user_agent="RubberDuckyPayload/v2.1",
            payload_details={
                "hostname": "MINSU-FINANCE-PC",
                "username": "minsu.park",
                "os_info": "Windows 11 Pro 64bit",
                "ducky_id": "RD-2026-002 (보안팀 훈련용 러버더키 2호)",
                "action": "usb_payload_executed"
            },
            timestamp=now - timedelta(minutes=10)
        ),
        EventLog(
            event_type=EventType.DUCKY_BEACON,
            token="DUCKY_USB_A",
            user_id=created_users[7].id, # 강지민 (CS 사원)
            ip_address="192.168.1.201",
            user_agent="USBBeaconPayload/v1.0",
            payload_details={
                "hostname": "JIMIN-CS-LAPTOP",
                "username": "jimin.kang",
                "os_info": "Windows 10 Pro 64bit",
                "ducky_id": "USB-2026-A (탕비실 투척 훈련용 USB)",
                "action": "usb_payload_executed"
            },
            timestamp=now - timedelta(minutes=5)
        ),

        # (5) 악성/훈련용 Wi-Fi(로그 AP) 접속 탐지 (WIFI_CONNECT)
        EventLog(
            event_type=EventType.WIFI_CONNECT,
            token="WP-2026-X",
            user_id=created_users[5].id,  # 최유진 (마케팅 대리)
            ip_address="192.168.50.23",
            user_agent="WifiProbe/1.0",
            payload_details={
                "equipment_name": "무선 보안점검용 Wi-Fi Pineapple",
                "ssid": "Company_Free_WiFi",
                "bssid": "00:13:37:AA:BB:CC",
                "status": "rogue_wifi_connected",
                "user_name": "최유진"
            },
            timestamp=now - timedelta(minutes=3)
        )
    ]

    for evt in sample_events:
        db.add(evt)

    # 7-1. 로그인 폼 제출 상세 로그 시드 데이터 (FormSubmitLog: 이메일 마스킹 없음, 비밀번호 일부 마스킹)
    sample_form_logs = [
        FormSubmitLog(
            token="token_form_01",
            user_id=created_users[2].id,  # 이영희 과장
            user_name="이영희",
            user_email="younghee.lee@company.com",
            detection_method="payload_user_email",
            submitted_email_or_id="younghee.lee@company.com",
            masked_password=mask_sensitive_data("LeeYoungHee2026!"),
            form_fields={},
            ip_address="192.168.1.88",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            is_simulation=False,
            timestamp=now - timedelta(minutes=36),
        ),
        FormSubmitLog(
            token="token_form_02",
            user_id=created_users[5].id,  # 최유진 대리
            user_name="최유진",
            user_email="yujin.choi@company.com",
            detection_method="payload_user_email",
            submitted_email_or_id="yujin.choi@company.com",
            masked_password=mask_sensitive_data("ChoiPassword99!"),
            form_fields={},
            ip_address="192.168.1.150",
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)",
            is_simulation=False,
            timestamp=now - timedelta(minutes=23),
        ),
    ]
    for flog in sample_form_logs:
        db.add(flog)

    # 8. 샘플 훈련 캠페인
    from app.models.campaign import Campaign, CampaignStatus
    sample_campaigns = [
        Campaign(
            name="2026 상반기 전사 피싱 메일 모의훈련",
            description="전 임직원 대상 새로운 환경 로그인 알림 메일 모의훈련",
            target_department="전체",
            template_code="naver_new_env_login",
            status=CampaignStatus.DRAFT,
        ),
    ]
    for c in sample_campaigns:
        db.add(c)

    await db.commit()

    # 9. 수집된 시드 이벤트를 기준으로 사용자별 보안 인식 점수 일괄 재계산
    from app.services.score_service import recompute_all_scores
    await recompute_all_scores(db)
