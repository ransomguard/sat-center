import json
import logging
from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

from app.core.database import get_db
from app.models.email_dispatch import EmailDispatch
from app.models.event_log import EventLog, EventType
from app.models.user import User
from app.core.events import stats_broadcaster
from app.services.score_service import recompute_user_score, SCORE_RULES
from app.services.campaign_service import resolve_campaign_for_token
from app.services.email_event_service import upsert_email_open

logger = logging.getLogger("sat_center.webhooks")

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])

# Mailtrap 이벤트명 정규화 ("soft bounce" -> "soft_bounce", "spam" -> "spam_complaint")
EVENT_ALIASES = {
    "spam": "spam_complaint",
}

# 사용자 행위 이벤트 -> EventLog 기록 대상
# 참고: open은 '최초 개봉 시각 보존' 로직으로 별도 처리하고,
#       click은 랜딩 페이지에서 처리하므로 웹훅에서는 기록하지 않습니다.
BEHAVIOR_EVENTS = {
    "spam_complaint": EventType.SPAM_COMPLAINT,
    "unsubscribe": EventType.UNSUBSCRIBE,
}

# 수신자가 메일을 받을 수 없는 확정 실패 이벤트 -> EmailDispatch.status = "failed"
# (soft bounce는 Mailtrap이 재시도하는 일시 오류이므로 상태를 변경하지 않음)
DELIVERY_FAILED_EVENTS = {"bounce", "reject", "suspension"}
DELIVERY_STATUS_EVENTS = {"delivery", "soft_bounce", *DELIVERY_FAILED_EVENTS}


def _normalize_event_name(raw: Optional[str]) -> str:
    name = (raw or "").strip().lower().replace(" ", "_").replace("-", "_")
    return EVENT_ALIASES.get(name, name)


def _extract_events(body: Any) -> List[Dict[str, Any]]:
    """Mailtrap 배치 포맷({"events": [...]}), 배열, 단일 객체 모두 지원"""
    if isinstance(body, dict) and isinstance(body.get("events"), list):
        events = body["events"]
    elif isinstance(body, list):
        events = body
    else:
        events = [body]
    return [e for e in events if isinstance(e, dict)]


def _parse_webhook_body(raw: bytes) -> Any:
    """
    Mailtrap 웹훅 본문을 파싱합니다.
    단일 JSON 객체/배열뿐 아니라, Mailtrap이 실제로 전송하는
    NDJSON(줄바꿈으로 구분된 다중 JSON 객체) 형식도 지원합니다.
    """
    text = raw.decode("utf-8").strip()
    if not text:
        return []
    # 1) 표준 JSON(단일 객체 또는 배열) 우선 시도
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 2) NDJSON: 줄 단위로 각각 파싱
    events = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        events.append(json.loads(line))  # 개별 줄이 깨졌으면 상위에서 예외 처리
    return events


def _to_bool(value: Any) -> bool:
    # custom_variables 값은 Mailtrap에서 문자열로 전달될 수 있음
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y")


def _parse_timestamp(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


async def _resolve_user_id(db: AsyncSession, custom_vars: Dict[str, Any], email_addr: str) -> Optional[int]:
    user_id_raw = custom_vars.get("user_id")
    if user_id_raw is not None and str(user_id_raw).isdigit():
        return int(user_id_raw)
    if email_addr:
        res = await db.execute(select(User.id).where(User.email == email_addr))
        return res.scalar_one_or_none()
    return None


async def _is_duplicate(db: AsyncSession, event_type: EventType, event_id: Optional[str]) -> bool:
    """Mailtrap 재전송(retry) 시 동일 event_id 중복 기록 및 점수 중복 반영 방지"""
    if not event_id:
        return False
    res = await db.execute(
        select(EventLog.id)
        .where(EventLog.event_type == event_type)
        .where(EventLog.payload_details["event_id"].as_string() == event_id)
        .limit(1)
    )
    return res.scalar_one_or_none() is not None


async def _update_dispatch_status(db: AsyncSession, email_token: str, event_name: str) -> Optional[EmailDispatch]:
    """발송 시점에 저장된 EmailDispatch를 email_token으로 찾아 웹훅 이벤트에 따라 상태만 갱신"""
    if not email_token:
        return None
    res = await db.execute(select(EmailDispatch).where(EmailDispatch.email_token == email_token))
    dispatch = res.scalar_one_or_none()
    if not dispatch:
        return None

    if event_name in DELIVERY_FAILED_EVENTS:
        dispatch.status = "failed"
    elif event_name == "delivery" and dispatch.status != "failed":
        dispatch.status = "delivered"

    await db.commit()
    return dispatch


@router.post("/mailtrap")
async def handle_mailtrap_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Mailtrap 공식 Webhook 수신 API
    - EmailDispatch는 메일 발송 시점에 저장되며, 웹훅은 email_token으로 찾아 상태만 갱신
    - delivery: status='delivered'
    - bounce / reject / suspension: 수신 불가 확정 -> status='failed' (사유 포함 로깅)
    - soft bounce: 일시 오류(재시도 대상)이므로 상태 변경 없이 로깅만 수행
    - open: EMAIL_OPEN 기록 및 보안 점수 -10점
    - click: LINK_CLICK 기록 (클릭 URL 포함) 및 보안 점수 -25점
    - spam: SPAM_COMPLAINT 기록 및 보안 점수 +20점 (스팸 신고)
    - unsubscribe: UNSUBSCRIBE 기록 (점수 변동 없음)
    - custom_variables.is_simulation=true 인 경우 시뮬레이션 이벤트로 분리 저장하며 점수에 반영하지 않음
    - 동일 event_id 재수신 시 중복 처리하지 않음
    """
    try:
        body = _parse_webhook_body(await request.body())
    except Exception as e:
        logger.error(f"[Webhook Error] Invalid JSON payload: {e}")
        raise HTTPException(status_code=400, detail="Invalid JSON format")

    processed_results = []
    for payload in _extract_events(body):
        event_name = _normalize_event_name(payload.get("event"))
        custom_vars = payload.get("custom_variables") or {}
        if not isinstance(custom_vars, dict):
            custom_vars = {}

        email_addr = payload.get("email") or custom_vars.get("target_email") or ""
        event_id = payload.get("event_id")
        ctx = {
            "custom_vars": custom_vars,
            "email_token": str(custom_vars.get("email_token") or ""),
            "email_addr": email_addr,
            "target_name": custom_vars.get("target_name") or "임직원",
            "template_id": custom_vars.get("template_id") or "naver_new_env_login",
            "is_simulation": _to_bool(custom_vars.get("is_simulation", False)),
            "user_id": await _resolve_user_id(db, custom_vars, email_addr),
            "occurred_at": _parse_timestamp(payload.get("timestamp")),
        }
        email_token = ctx["email_token"]

        logger.info(f"[Mailtrap Webhook] Received Event: '{event_name}', Token: '{email_token}', Email: '{email_addr}', EventID: '{event_id}'")

        if event_name in DELIVERY_STATUS_EVENTS:
            dispatch = await _update_dispatch_status(db, email_token, event_name)
            if not dispatch:
                logger.warning(f"[Mailtrap Webhook] 발송 이력 없음 ({event_name}): token='{email_token}', email='{email_addr}'")
                processed_results.append({"event": event_name, "token": email_token, "status": "dispatch_not_found"})
                continue

            result = {"event": event_name, "token": email_token, "status": dispatch.status}
            if event_name != "delivery":
                result.update({
                    "reason": payload.get("reason") or payload.get("response"),
                    "response_code": payload.get("response_code"),
                    "bounce_category": payload.get("bounce_category"),
                })
                logger.warning(f"[Mailtrap Webhook] 발송 오류 ({event_name}): {email_addr} - {result['reason']} (code={result['response_code']}, category={result['bounce_category']})")

            await stats_broadcaster.broadcast({"type": "email_dispatched", "status": dispatch.status})
            processed_results.append(result)

        elif event_name == "click":
            # 링크 클릭은 랜딩 페이지 접속에서 기록/감점하므로 웹훅에서는 중복 처리하지 않음
            processed_results.append({
                "event": event_name, "token": email_token,
                "status": "ignored_click_handled_by_landing"
            })

        elif event_name == "open":
            # 개봉 이벤트: email_token별 '가장 이른 개봉 시각'만 보존
            # (랜딩 접속이 먼저 개봉을 기록했을 수 있고, 웹훅 open은 지연될 수 있음)
            campaign_id, is_late = await resolve_campaign_for_token(db, email_token)
            created, updated = await upsert_email_open(
                db,
                token=email_token,
                occurred_at=ctx["occurred_at"],
                user_id=ctx["user_id"],
                campaign_id=campaign_id,
                is_simulation=ctx["is_simulation"],
                is_late=is_late,
                detection_method="mailtrap_webhook_open",
                ip_address=payload.get("ip") or "Mailtrap-Webhook",
                user_agent=payload.get("user_agent") or "Mailtrap-Webhook",
                extra={
                    "user_name": ctx["target_name"],
                    "user_email": email_addr,
                    "event_id": event_id,
                    "message_id": payload.get("message_id"),
                    "category": payload.get("category"),
                },
                overwrite_if_earlier=True,
            )

            result = {"event": event_name, "token": email_token}
            if created:
                result["status"] = "recorded_late" if is_late else "recorded"
                if not ctx["is_simulation"] and not is_late:
                    result["score_delta"] = SCORE_RULES.get("email_open", 0)
                    result["new_score"] = await recompute_user_score(db, ctx["user_id"])
                await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": "email_open"})
            elif updated:
                result["status"] = "open_time_updated"
            else:
                result["status"] = "duplicate_ignored"
            processed_results.append(result)

        elif event_name in BEHAVIOR_EVENTS:
            event_type = BEHAVIOR_EVENTS[event_name]
            if await _is_duplicate(db, event_type, event_id):
                processed_results.append({"event": event_name, "token": email_token, "status": "duplicate_ignored"})
                continue

            payload_details = {
                "equipment_name": f"Email Campaign ({ctx['template_id']})",
                "is_simulation": ctx["is_simulation"],
                "user_id": ctx["user_id"],
                "user_name": ctx["target_name"],
                "user_email": email_addr,
                "detection_method": f"mailtrap_webhook_{event_name}",
                "email_token": email_token,
                "event_id": event_id,
                "message_id": payload.get("message_id"),
                "category": payload.get("category"),
                "sending_domain_name": payload.get("sending_domain_name"),
            }
            if event_name == "spam_complaint":
                payload_details["action"] = "email_reported_successfully"

            # 소속 캠페인 연동 및 종료된 캠페인의 지각 이벤트 판별
            campaign_id, is_late = await resolve_campaign_for_token(db, email_token)
            if campaign_id:
                payload_details["campaign_id"] = campaign_id
            if is_late:
                payload_details["late_event"] = True

            ip_address = payload.get("ip") or "Mailtrap-Webhook"
            user_agent = payload.get("user_agent") or "Mailtrap-Webhook"
            event_log = EventLog(
                event_type=event_type,
                token=(email_token or f"emt_mailtrap_{event_name}")[:64],
                user_id=ctx["user_id"],
                campaign_id=campaign_id,
                is_simulation=ctx["is_simulation"],
                ip_address=str(ip_address)[:45],
                user_agent=str(user_agent)[:500],
                payload_details=payload_details,
            )
            if ctx["occurred_at"]:
                event_log.timestamp = ctx["occurred_at"]
            db.add(event_log)
            await db.commit()

            result = {"event": event_name, "token": email_token, "status": "recorded"}
            if is_late:
                result["status"] = "recorded_late"
            # 시뮬레이션/지각 이벤트는 실제 사용자 보안 점수에 반영하지 않음
            # (email_token + event_type별 최초 1회만 실제 점수 변동으로 반영됨)
            score_delta = SCORE_RULES.get(event_type.value, 0)
            if score_delta and not ctx["is_simulation"] and not is_late:
                result["score_delta"] = score_delta
                result["new_score"] = await recompute_user_score(db, ctx["user_id"])

            await stats_broadcaster.broadcast({"type": "event_log_created", "event_type": event_type.value})
            processed_results.append(result)

        else:
            processed_results.append({"event": event_name, "status": "ignored_unhandled"})

    return {
        "status": "success",
        "processed_count": len(processed_results),
        "results": processed_results
    }
