from typing import Optional, Dict, Any
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.email_dispatch import EmailDispatch
from app.models.event_log import EventLog, EventType
from app.core.events import stats_broadcaster
from app.core.mailer import PREVIEW_EMAIL_TOKEN
from app.services.score_service import recompute_user_score
from app.services.campaign_service import resolve_campaign_for_token
from app.services.email_event_service import upsert_email_open
from app.services.qr_service import resolve_qr_for_token, qr_payload_tag


async def record_landing_click(
    db: AsyncSession,
    token: Optional[str],
    client_ip: Optional[str],
    user_agent: Optional[str],
    template_id: str = "",
) -> Dict[str, Any]:
    """
    훈련용 메일에서 랜딩 페이지 진입(링크 클릭)을 기록하고 email_token으로 대상 사용자를 탐지합니다.

    - email_token이 등록된 발송 이력(EmailDispatch)과 일치할 때만 LINK_CLICK 이벤트를 수집하고 점수에 반영합니다.
    - 점수 반영은 recompute 기반이므로 (email_token, link_click)별 최초 1회만 감점됩니다.
    - 등록되지 않은 토큰은 기록·감점에서 제외합니다.
    """
    info: Dict[str, Any] = {
        "token": token or "",
        "template_id": template_id,
        "target_name": "임직원",
        "target_email": None,
        "user_id": None,
        "recorded": False,
    }
    if not token:
        return info

    dispatch = (await db.execute(
        select(EmailDispatch).where(EmailDispatch.email_token == token)
    )).scalar_one_or_none()
    if not dispatch:
        # 발송 이력에 없는 토큰이면 QR 발급 토큰인지 확인 -> QR 유입으로 탐지/기록
        qr = await resolve_qr_for_token(db, token)
        if qr:
            qr_details = {
                "is_simulation": False,
                "user_id": None,
                "detection_method": "qr_landing_scan",
                "template_id": template_id,
                **qr_payload_tag(qr),
            }
            db.add(EventLog(
                event_type=EventType.QR_SCAN,
                token=token,
                user_id=None,
                campaign_id=None,
                is_simulation=False,
                ip_address=(client_ip or "0.0.0.0")[:45],
                user_agent=(user_agent or "Unknown")[:500],
                payload_details=qr_details,
            ))
            await db.commit()
            await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "qr_scan"})
            info["recorded"] = True
            info["via_qr"] = True
            return info

        if token == PREVIEW_EMAIL_TOKEN:
            # 템플릿 미리보기 토큰: 실제 사용자 없이 '시뮬레이션 데이터'로 개봉→클릭 순서로 기록한다.
            now = datetime.now()
            # 개봉 먼저(이른 시각)
            await upsert_email_open(
                db,
                token=token,
                occurred_at=now,
                user_id=None,
                campaign_id=None,
                is_simulation=True,
                is_late=False,
                detection_method="email_preview_open",
                ip_address=client_ip,
                user_agent=user_agent,
                extra={"template_id": template_id},
            )
            click_exists = (await db.execute(
                select(EventLog.id).where(
                    EventLog.token == token,
                    EventLog.event_type == EventType.LINK_CLICK,
                ).limit(1)
            )).scalar_one_or_none()
            if not click_exists:
                db.add(EventLog(
                    event_type=EventType.LINK_CLICK,
                    token=token,
                    user_id=None,
                    campaign_id=None,
                    is_simulation=True,
                    ip_address=(client_ip or "0.0.0.0")[:45],
                    user_agent=(user_agent or "Unknown")[:500],
                    payload_details={
                        "is_simulation": True,
                        "user_id": None,
                        "detection_method": "email_preview_click",
                        "template_id": template_id,
                    },
                    timestamp=now + timedelta(milliseconds=1),
                ))
                await db.commit()
                await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "link_click"})
            info["recorded"] = True
            info["is_preview"] = True
            return info
        return info

    info["template_id"] = dispatch.template_id or template_id
    info["target_name"] = dispatch.target_name or "임직원"
    info["target_email"] = dispatch.target_email
    info["user_id"] = dispatch.user_id

    campaign_id, is_late = await resolve_campaign_for_token(db, token)
    payload_details = {
        "equipment_name": f"Email Campaign ({info['template_id']})",
        "is_simulation": dispatch.is_simulation,
        "user_id": dispatch.user_id,
        "user_name": info["target_name"],
        "user_email": dispatch.target_email,
        "detection_method": "email_landing_click",
        "email_token": token,
        "template_id": info["template_id"],
    }
    if campaign_id:
        payload_details["campaign_id"] = campaign_id
    if is_late:
        payload_details["late_event"] = True

    # 이벤트 순서 보장: 개봉(→클릭→폼제출). 같은 접속 순간이라도 개봉 타임스탬프가 클릭보다 앞서도록
    # 개봉을 먼저(이른 시각) 기록하고 클릭은 1ms 뒤로 둔다.
    now = datetime.now()

    # 링크 클릭은 개봉을 전제하므로, 접속 시각을 개봉 시각으로 기록합니다.
    # (개봉은 웹훅을 쓰지 않고 landing/result-view 실제 접속으로만 집계. 이미 기록돼 있으면 무시)
    await upsert_email_open(
        db,
        token=token,
        occurred_at=now,
        user_id=dispatch.user_id,
        campaign_id=campaign_id,
        is_simulation=dispatch.is_simulation,
        is_late=is_late,
        detection_method="email_landing_implied_open",
        ip_address=client_ip,
        user_agent=user_agent,
        extra={
            "user_name": info["target_name"],
            "user_email": dispatch.target_email,
            "template_id": info["template_id"],
        },
    )

    # 링크 클릭은 (token, link_click)별 최초 1회만 기록한다. (재방문 시 중복 행 생성 방지)
    click_exists = (await db.execute(
        select(EventLog.id).where(
            EventLog.token == token,
            EventLog.event_type == EventType.LINK_CLICK,
        ).limit(1)
    )).scalar_one_or_none()
    if not click_exists:
        db.add(EventLog(
            event_type=EventType.LINK_CLICK,
            token=token,
            user_id=dispatch.user_id,
            campaign_id=campaign_id,
            is_simulation=dispatch.is_simulation,
            ip_address=(client_ip or "0.0.0.0")[:45],
            user_agent=(user_agent or "Unknown")[:500],
            payload_details=payload_details,
            timestamp=now + timedelta(milliseconds=1),
        ))
        await db.commit()
        await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "link_click"})

    if not dispatch.is_simulation and not is_late:
        await recompute_user_score(db, dispatch.user_id)

    info["recorded"] = True
    return info



async def record_result_view_events(
    db: AsyncSession,
    email_token: Optional[str],
    track_list: list,
    client_ip: Optional[str],
    user_agent: Optional[str],
) -> Dict[str, Any]:
    """
    메일 링크가 landing을 거치지 않고 result-view로 바로 접근하는 경우를 처리한다.

    - email_token으로 발송 이력(EmailDispatch)을 조회해 대상 사용자를 탐지한다.
    - tracks에 명시된 이전 과정(mail_open/mail_click/form_submit) 중 **아직 기록되지 않은**
      이벤트만 멱등하게 기록한다. (이미 있으면 중복 생성하지 않음)
    - LINK_CLICK을 새로 기록하면 '클릭은 개봉을 전제'하므로 EMAIL_OPEN도 보강(upsert)한다.
    - 등록되지 않은 토큰은 기록 대상에서 제외한다.
    반환값: {"recorded_types": [...]}
    """
    info: Dict[str, Any] = {"recorded_types": []}
    if not email_token or not track_list:
        return info

    dispatch = (await db.execute(
        select(EmailDispatch).where(EmailDispatch.email_token == email_token)
    )).scalar_one_or_none()
    if not dispatch:
        return info

    campaign_id, is_late = await resolve_campaign_for_token(db, email_token)
    target_name = dispatch.target_name or "임직원"
    template_id = dispatch.template_id or ""

    def _details(method: str) -> Dict[str, Any]:
        d = {
            "equipment_name": f"Email Campaign ({template_id})",
            "is_simulation": dispatch.is_simulation,
            "user_id": dispatch.user_id,
            "user_name": target_name,
            "user_email": dispatch.target_email,
            "detection_method": method,
            "email_token": email_token,
            "template_id": template_id,
        }
        if campaign_id:
            d["campaign_id"] = campaign_id
        if is_late:
            d["late_event"] = True
        return d

    async def _upsert_open(method: str, occurred_at: datetime) -> bool:
        return await upsert_email_open(
            db,
            token=email_token,
            occurred_at=occurred_at,
            user_id=dispatch.user_id,
            campaign_id=campaign_id,
            is_simulation=dispatch.is_simulation,
            is_late=is_late,
            detection_method=method,
            ip_address=client_ip,
            user_agent=user_agent,
            extra={
                "user_name": target_name,
                "user_email": dispatch.target_email,
                "template_id": template_id,
            },
        )

    async def _record_once(evt: EventType, method: str, occurred_at: datetime) -> bool:
        """(token, event_type) 미존재 시에만 명시 타임스탬프로 기록 (멱등)."""
        exists = (await db.execute(
            select(EventLog.id).where(
                EventLog.token == email_token,
                EventLog.event_type == evt,
            ).limit(1)
        )).scalar_one_or_none()
        if exists:
            return False
        db.add(EventLog(
            event_type=evt,
            token=email_token,
            user_id=dispatch.user_id,
            campaign_id=campaign_id,
            is_simulation=dispatch.is_simulation,
            ip_address=(client_ip or "0.0.0.0")[:45],
            user_agent=(user_agent or "Unknown")[:500],
            payload_details=_details(method),
            timestamp=occurred_at,
        ))
        await db.commit()
        await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": evt.value})
        return True

    # 이벤트 순서 보장: 개봉 < 클릭 < 폼제출 (track_list 순서와 무관하게 명시 타임스탬프로 고정)
    # 클릭이 있으면 개봉을 전제하므로 개봉도 포함한다.
    now = datetime.now()
    want_open = "mail_open" in track_list or "mail_click" in track_list
    recorded_any = False

    if want_open:
        method = "result_view_open" if "mail_open" in track_list else "result_view_implied_open"
        if await _upsert_open(method, now):
            info["recorded_types"].append(EventType.EMAIL_OPEN.value)
            recorded_any = True

    if "mail_click" in track_list:
        if await _record_once(EventType.LINK_CLICK, "result_view_mail_click", now + timedelta(milliseconds=1)):
            info["recorded_types"].append(EventType.LINK_CLICK.value)
            recorded_any = True

    if "form_submit" in track_list:
        if await _record_once(EventType.FORM_SUBMIT, "result_view_form_submit", now + timedelta(milliseconds=2)):
            info["recorded_types"].append(EventType.FORM_SUBMIT.value)
            recorded_any = True

    if recorded_any and not dispatch.is_simulation and not is_late:
        await recompute_user_score(db, dispatch.user_id)

    return info
