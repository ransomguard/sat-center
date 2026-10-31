"""
미등록(user/device) 상태로 수집된 과거 이벤트를 사후에 소급 연동하는 서비스.

- 사용자 추가/수정 시: 이메일이 일치하는 과거 '미등록 계정' 이벤트를 찾아 user_id/표시정보를 채우고 점수 재계산
- 개인 기기(Device) 추가/수정 시: mac/serial이 일치하는 과거 '미등록 기기' 이벤트를 찾아 소유 사용자로 연동하고 점수 재계산

payload_details(JSON)는 Mutable 추적이 아니므로 반드시 새 dict로 재할당하여 변경을 감지시킨다.
"""
import logging
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_

from app.models.event_log import EventLog
from app.models.wifi_pro import WifiProLog
from app.models.form_submit_log import FormSubmitLog
from app.models.user import User
from app.models.device import Device
from app.models.equipment import TrainingEquipment
from app.services.score_service import recompute_user_score

logger = logging.getLogger("sat_center.backfill")


async def backfill_events_for_user(db: AsyncSession, user: User) -> int:
    """
    user.email과 일치하는 과거 '미등록' 이벤트(user_id 미지정)를 찾아 해당 사용자로 소급 연동한다.
    연동된 이벤트가 있으면 사용자 점수를 재계산한다. 반환값은 연동된 이벤트 수.
    """
    if not user or not user.email:
        return 0

    email = user.email
    stmt = select(EventLog).where(
        EventLog.user_id.is_(None),
        or_(
            func.json_extract(EventLog.payload_details, "$.raw_email") == email,
            func.json_extract(EventLog.payload_details, "$.user_email") == email,
        ),
    )
    events = (await db.execute(stmt)).scalars().all()

    for evt in events:
        details = dict(evt.payload_details or {})
        details["user_status"] = "registered"
        details["user_id"] = user.id
        details["user_name"] = user.name
        details["user_email"] = email
        if user.position:
            details["user_position"] = user.position
        details["backfilled"] = True
        evt.user_id = user.id
        evt.payload_details = details  # JSON 변경 감지를 위해 재할당

    form_stmt = select(FormSubmitLog).where(
        FormSubmitLog.user_id.is_(None),
        or_(
            FormSubmitLog.user_email == email,
            FormSubmitLog.submitted_email_or_id == email,
        ),
    )
    form_logs = (await db.execute(form_stmt)).scalars().all()
    for flog in form_logs:
        flog.user_id = user.id
        flog.user_name = user.name
        flog.user_email = email

    if events or form_logs:
        await db.commit()
    if events:
        await recompute_user_score(db, user.id)
        logger.info(f"[Backfill] User {user.id} ({email}): {len(events)}건의 과거 미등록 이벤트 소급 연동")

    return len(events)


async def backfill_events_for_device(db: AsyncSession, device: Device) -> int:
    """
    device의 식별자(mac/serial/token)와 일치하는 과거 '미등록 기기' 이벤트(user_id 미지정)를 찾아
    소유 사용자로 소급 연동한다. 연동된 이벤트가 있으면 소유자 점수를 재계산한다.
    """
    if not device:
        return 0

    identifiers = [v for v in [device.mac_address, device.serial_number, device.device_token] if v]
    if not identifiers:
        return 0

    stmt = select(EventLog).where(
        EventLog.user_id.is_(None),
        func.json_extract(EventLog.payload_details, "$.mac_or_serial").in_(identifiers),
    )
    events = (await db.execute(stmt)).scalars().all()

    pro_stmt = select(WifiProLog).where(
        WifiProLog.user_id.is_(None),
        WifiProLog.mac_or_serial.in_(identifiers),
    )
    pro_logs = (await db.execute(pro_stmt)).scalars().all()

    if not events and not pro_logs:
        return 0

    owner = (await db.execute(select(User).where(User.id == device.user_id))).scalar_one_or_none()

    for evt in events:
        details = dict(evt.payload_details or {})
        details["user_status"] = "registered"
        details["user_id"] = device.user_id
        if owner:
            details["user_name"] = owner.name
            details["user_email"] = owner.email
        details["device_name"] = device.device_name
        details["detection_method"] = "target_device_mac"
        details["backfilled"] = True
        evt.user_id = device.user_id
        evt.payload_details = details  # JSON 변경 감지를 위해 재할당

    for pro in pro_logs:
        pro.user_id = device.user_id
        if owner:
            pro.user_name = owner.name
            pro.user_email = owner.email
        pro.detection_method = "target_device_mac"

    await db.commit()
    if events:
        await recompute_user_score(db, device.user_id)
    logger.info(f"[Backfill] Device {device.id} -> User {device.user_id}: {len(events)}건의 과거 미등록 기기 이벤트, {len(pro_logs)}건의 Wi-Fi Pro 로그 소급 연동")

    return len(events)


async def backfill_events_for_equipment(db: AsyncSession, equipment: TrainingEquipment) -> int:
    """
    훈련 전용 장비(TrainingEquipment)의 식별자(device_token/serial_number)와 일치하는 과거 이벤트의
    token을 찾아 payload_details.equipment_name을 해당 장비명으로 채운다(표시 보정, 점수와 무관).

    트래킹 수신 시 토큰이 미등록이면 equipment_name이 기본값/토큰값으로 기록되는데,
    장비가 나중에 등록되면 이를 실제 장비명으로 소급 반영한다.
    """
    if not equipment:
        return 0

    identifiers = [v for v in [equipment.device_token, equipment.serial_number] if v]
    if not identifiers:
        return 0

    stmt = select(EventLog).where(EventLog.token.in_(identifiers))
    events = (await db.execute(stmt)).scalars().all()
    if not events:
        return 0

    for evt in events:
        details = dict(evt.payload_details or {})
        details["equipment_name"] = equipment.equipment_name
        details["equipment_backfilled"] = True
        evt.payload_details = details  # JSON 변경 감지를 위해 재할당

    await db.commit()
    logger.info(f"[Backfill] Equipment {equipment.id} ({equipment.equipment_name}): {len(events)}건의 과거 이벤트 장비명 소급 반영")

    return len(events)
