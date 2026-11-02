"""
사내 보안인식 모의훈련 동적 경고 안내문 생성 모듈.

훈련 대상자의 유입 경로(tracks 및 token)를 분석하여,
해당 임직원이 실제로 노출되고 수행한 '모든' 위험 행위(QR 스캔, 링크 클릭, 폼 제출, Wi-Fi 접속, USB 등)를
포괄하여 탐지 행위, 실제 발생 피해, 맞춤 대응 수칙을 누락 없이 동적으로 생성합니다.
(단, 수행하지 않은 타 훈련 유형의 정보는 철저히 배제하여 훈련 정보 비대칭성 유지)
"""
from typing import List
from app.core.config import settings


def build_security_warning_text(tracks: str = "", token: str = "") -> str:
    """
    tracks(복수 콤마 구분) 및 token에 기반하여 맞춤형 보안 훈련 경고문 텍스트를 생성합니다.
    연쇄적으로 발생한 모든 위험 행위(예: qr_scan + form_submit)를 종합하여 안내합니다.
    """
    track_list = [t.strip().lower() for t in (tracks or "").split(",") if t.strip()]
    token_lower = (token or "").lower()

    # 1. 감지된 행위 플래그 추출
    has_qr = any(t in track_list for t in ("qr_scan", "qr")) or token_lower.startswith("qr_")
    has_wifi = any("wifi" in t for t in track_list) or "wifi" in token_lower or token_lower.startswith("wp-")
    has_usb = any(t in track_list for t in ("usb_drop", "ducky_beacon")) or "usb" in token_lower
    has_email = any(t in track_list for t in ("email_open", "link_click")) or token_lower.startswith("emt_")
    has_form = any(t in track_list for t in ("form_submit", "submit"))

    # 단일 tracks 누락 시 token 기반 폴백
    if not (has_qr or has_wifi or has_usb or has_email or has_form):
        if token_lower.startswith("emt_"):
            has_email = True
        elif token_lower.startswith("qr_"):
            has_qr = True
        elif token_lower.startswith("wp-"):
            has_wifi = True

    # 2. [1. 탐지된 위험 행위] 동적 합성
    # 2-1) 접속 경로
    path_descs = []
    if has_qr:
        path_descs.append("인쇄물, 안내 포스터 등에 포함된 미검증 QR 코드 스캔 (Qshing)")
    if has_email:
        path_descs.append("사내 보안 검증을 거치지 않은 외부 피싱 이메일 본문 링크 클릭")
    if has_wifi:
        path_descs.append("보안 통제를 벗어난 비인가 사설 무선 네트워크(Rogue Wi-Fi) 접속")
    if has_usb:
        path_descs.append("출처 불명의 분실/방치된 이동식 저장매체(USB 메모리) 업무 PC 연결")
    if not path_descs:
        path_descs.append("보안 검증을 거치지 않은 외부 비인가 웹페이지 접속")

    # 2-2) 발생 행위 (수행한 모든 단계 순서대로 나열)
    action_steps = []
    step_num = 1
    if "email_open" in track_list:
        action_steps.append(f"  [{step_num}단계] 출처 미확인 외부 의심 이메일 열람 및 외부 리소스(트래킹 픽셀) 로드")
        step_num += 1
    if "link_click" in track_list or (has_email and not has_qr and not has_wifi and not has_usb):
        action_steps.append(f"  [{step_num}단계] 이메일 본문 내 외부 링크 클릭 및 연결 웹페이지 접속")
        step_num += 1
    if has_qr:
        action_steps.append(f"  [{step_num}단계] 미검증 QR 코드를 모바일/개인 단말로 스캔하여 연결 웹페이지 접속")
        step_num += 1
    if has_wifi:
        action_steps.append(f"  [{step_num}단계] 암호화되지 않은 비인가 무선 네트워크 연결 및 접속 인증(캡티브 포털) 페이지 진입")
        step_num += 1
    if has_usb:
        action_steps.append(f"  [{step_num}단계] 습득한 이동식 저장장치(USB)를 업무 PC에 연결하고 내부 파일 열람 시도")
        step_num += 1
    if has_form:
        if has_wifi:
            action_steps.append(f"  [위험 행위] 비인가 무선 네트워크 인증 또는 연결 웹페이지에 계정 자격증명(ID/비밀번호 등) 직접 입력 및 제출 발생")
        else:
            action_steps.append(f"  [위험 행위] 연결된 웹페이지(접속 인증/로그인 폼 등)에 계정 자격증명(ID/비밀번호 등) 직접 입력 및 제출 발생")
    action_steps.append("  [공통 행위] 보안 점검용 안내문 파일 자동 다운로드(Drive-by Download) 발생")

    # 2-3) 취약 요소
    vuln_points = []
    if has_qr:
        vuln_points.append("육안으로 도착지 URL 식별이 불가능한 QR 코드의 특성 악용")
    if has_email:
        vuln_points.append("발신처 불명 안내(비밀번호 만료, 보안 통지, 이벤트 등)에 대한 무비판적 신뢰")
    if has_wifi:
        vuln_points.append("무선 통신 패킷 스니핑 및 중간자 공격(MitM)에 대한 경계 부족")
    if has_usb:
        vuln_points.append("물리적 이동식 매체에 대한 호기심 및 자동실행(Autorun) 방어 미흡")
    if has_form:
        vuln_points.append("신뢰성이 검증되지 않은 웹페이지의 인증/정보 입력 요구에 대해 정당성 확인 없이 자격증명을 입력한 부주의")
    if not vuln_points:
        vuln_points.append("본인이 직접 요청하거나 신뢰 검증을 거치지 않은 임의 파일 수신 허용")

    incident_summary = (
        f"■ 접속 경로 : {', '.join(path_descs)}\n"
        f"■ 발생 행위 (탐지된 세부 단계) :\n" + "\n".join(action_steps) + "\n"
        f"■ 취약 요소 : {', '.join(vuln_points)}"
    )

    # 3. [2. 실제 공격 상황이었다면 발생할 수 있었던 피해] 동적 합성
    threat_items = []
    idx = 1

    # 폼 제출이 있었던 경우 (계정 유출 최우선 경고)
    if has_form:
        threat_items.append(
            f"① 사내 시스템 로그인 자격증명(ID/PW) 즉시 유출 (Credential Harvesting)\n"
            f"   - 입력하신 임직원 업무 계정(SSO/포털/메일)과 비밀번호가 해커 서버로 실시간 평문 전송\n"
            f"   - 탈취된 정상 계정을 도용한 사내 주요 인트라넷, 인사/재무 시스템 및 DB 비인가 침투"
        )
        idx += 1
        threat_items.append(
            f"② 임직원 계정 도용을 통한 2차 표적 공격(스피어피싱) 대량 유포\n"
            f"   - 장악된 정상 임직원 메일/메신저를 교두보 삼아 사내 동료 및 외부 협력사로 피싱 피해 확산"
        )
        idx += 1

    # QR 스캔이 있었던 경우
    if has_qr:
        num_str = ["①", "②", "③", "④", "⑤"][idx - 1] if idx <= 5 else f"{idx}."
        threat_items.append(
            f"{num_str} 모바일 악성 애플리케이션(APK) 강제 설치 및 단말 권한 장악\n"
            f"   - 사내 보안 업데이트나 필수 앱을 사칭하여 스마트폰 내 스파이웨어 설치 유도\n"
            f"   - 단말 내 연락처, 통화 기록, 문자메시지, 2차 인증(SMS/OTP) 정보 실시간 가로채기"
        )
        idx += 1

    # Wi-Fi 접속이 있었던 경우
    if has_wifi:
        num_str = ["①", "②", "③", "④", "⑤"][idx - 1] if idx <= 5 else f"{idx}."
        threat_items.append(
            f"{num_str} 무선 네트워크 패킷 도청 및 중간자 공격 (MitM / Packet Sniffing)\n"
            f"   - 암호화되지 않은 Wi-Fi를 경유하는 모든 업무 통신 데이터 및 로그인 세션 쿠키 실시간 감청\n"
            f"   - 가짜 DNS 응답을 통해 정상 사이트 접속 시에도 조작된 피싱 웹페이지로 강제 유도"
        )
        idx += 1

    # USB 연결이 있었던 경우
    if has_usb:
        num_str = ["①", "②", "③", "④", "⑤"][idx - 1] if idx <= 5 else f"{idx}."
        threat_items.append(
            f"{num_str} 하드웨어 에뮬레이션 공격 (BadUSB / 러버더키) 및 관리자 권한 탈취\n"
            f"   - 단순 메모리가 아닌 키보드 장치로 위장하여 공격자의 악성 쉘 명령을 초고속 자동 실행\n"
            f"   - 폐쇄망 및 인터넷 차단 단말이라도 백신을 우회하여 업무 PC 내 기밀 문서 무단 복제"
        )
        idx += 1

    # 공통 시스템 피해 (랜섬웨어 및 내부망 확산)
    num_str = ["①", "②", "③", "④", "⑤"][idx - 1] if idx <= 5 else f"{idx}."
    threat_items.append(
        f"{num_str} 랜섬웨어(Ransomware) 감염 및 전사 내부망 확산 (Lateral Movement)\n"
        f"   - 비인가 다운로드 파일을 매개로 업무 PC 및 사내 공유 폴더 내 모든 파일 암호화\n"
        f"   - 감염된 1대의 단말을 은닉 거점(Backdoor) 삼아 전사 중앙 서버로 2차 침해 확산"
    )

    threat_analysis = "\n\n".join(threat_items)

    # 4. [3. 임직원 필수 보안 수칙 및 대응 요령] 동적 합성
    rule_items = []
    r_idx = 1

    # 폼 제출 수칙
    if has_form:
        rule_items.append(
            f"{r_idx}) 비인가/의심 웹페이지에 계정 정보를 입력한 경우 즉시 비밀번호 변경 및 신고\n"
            f"   - 정식 인가되지 않은 사이트에 패스워드를 입력했다면 지체 없이 사내 공식 포털에서 비밀번호를 재설정하십시오.\n"
            f"   - 동일한 비밀번호를 사용하는 타 업무 시스템 및 외부 계정의 비밀번호도 즉시 변경해야 합니다."
        )
        r_idx += 1

    # QR 수칙
    if has_qr:
        rule_items.append(
            f"{r_idx}) 출처가 불분명한 QR 코드 스캔 금지 및 실제 연결 도메인 확인\n"
            f"   - 인쇄물이나 안내판의 QR 코드를 무분별하게 스캔하지 마십시오.\n"
            f"   - QR 스캔 시 브라우저 주소창의 실제 연결 도메인이 공식 도메인인지 반드시 확인하십시오."
        )
        r_idx += 1

    # 이메일 수칙
    if has_email:
        rule_items.append(
            f"{r_idx}) 발신자 이메일 주소(도메인 철자) 교차 확인 및 본문 링크 직접 클릭 자제\n"
            f"   - 발신자 표시 이름 뒤의 실제 이메일 도메인(유사 도메인 철자)을 반드시 대조하십시오.\n"
            f"   - 계정 만료나 인증을 요구하는 메일은 본문 링크를 누르지 말고 공식 사이트에 직접 접속하십시오."
        )
        r_idx += 1

    # Wi-Fi 수칙
    if has_wifi:
        rule_items.append(
            f"{r_idx}) 비인가 무료 Wi-Fi 접속 금지 및 사내 공인 무선망/VPN 사용\n"
            f"   - 공공장소나 외부에서 출처가 불분명한 무료 무선 네트워크 접속을 금지하십시오.\n"
            f"   - 업무용 단말은 반드시 사내 보안 Wi-Fi 또는 테더링을 이용하고 외부망에선 사내 VPN을 경유하십시오."
        )
        r_idx += 1

    # USB 수칙
    if has_usb:
        rule_items.append(
            f"{r_idx}) 습득한 이동식 저장매체(USB) PC 연결 절대 금지 및 즉시 분실물 인계\n"
            f"   - 사내외에서 습득한 정체불명의 USB는 절대 PC에 꽂지 말고 정보보안팀으로 즉시 인계하십시오.\n"
            f"   - 인가되지 않은 개인 저장매체의 업무용 단말 연결을 엄격히 금지합니다."
        )
        r_idx += 1

    # 공통 다운로드 수칙
    rule_items.append(
        f"{r_idx}) 의도하지 않은 파일이 자동 다운로드된 경우 즉시 영구 삭제\n"
        f"   - \"파일을 실행하지 않았으니 안전하다\"는 생각은 금물입니다.\n"
        f"   - 본인이 요청하지 않은 미확인 파일은 절대 실행하지 말고 즉시 영구 삭제(Shift+Del)하십시오."
    )
    r_idx += 1

    # 공통 신고 수칙
    rule_items.append(
        f"{r_idx}) 의심 징후 발견 시 지체 없이 정보보안팀 신고\n"
        f"   - 보안 사고가 의심되는 경우 혼자 조치하려 하지 마시고 지체 없이 정보보안팀으로 신고해 주십시오."
    )

    action_rules = "\n\n".join(rule_items)

    return f"""
================================================================================
                    [보안 통지] 사내 보안인식 모의훈련 경고 안내문
================================================================================

본 문서는 사내 임직원 정보보안 인식 제고를 위해 불시에 진행된
사내 보안인식 모의훈련에 의해 다운로드되었습니다.

귀하의 PC는 안전하며, 어떠한 악성코드나 유해 프로그램도 실행되지 않았습니다.
다만 실제 공격 상황이었다면 심각한 침해 사고로 직결될 수 있었던 위험 행위가 감지되었으므로
아래 내용을 반드시 숙지하여 주시기 바랍니다.

--------------------------------------------------------------------------------
1. 탐지된 위험 행위 (Incident Summary)
--------------------------------------------------------------------------------
{incident_summary}

--------------------------------------------------------------------------------
2. 실제 공격 상황이었다면 발생할 수 있었던 피해
--------------------------------------------------------------------------------
이번 상황이 실제 외부 공격자의 표적형 해킹 공격이었다면
본 안내문 대신 다음과 같은 악성코드가 즉시 또는 백그라운드에서 실행되었을 것입니다.

{threat_analysis}

--------------------------------------------------------------------------------
3. 임직원 필수 보안 수칙 및 대응 요령
--------------------------------------------------------------------------------
{action_rules}

--------------------------------------------------------------------------------
정보보안은 전 임직원의 일상적인 주의와 실천에서 시작됩니다.
본 훈련과 관련된 문의 또는 의심 징후 신고는 아래 연락처로 접수해 주시기 바랍니다.

■ 문의 및 이상 징후 신고 : 사내 정보보안팀 ({settings.security_contact_email})
================================================================================
""".strip()
