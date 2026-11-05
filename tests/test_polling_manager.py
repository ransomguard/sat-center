import asyncio
import pytest
from app.services.polling_manager import PollingManager, make_client_session_key


@pytest.mark.asyncio
async def test_polling_manager_completes_when_true():
    manager = PollingManager()
    call_count = 0

    async def mock_job():
        nonlocal call_count
        call_count += 1
        if call_count >= 3:
            return True  # 3회차에 완료
        return False

    session = "test_sess_1"
    manager.start_polling(session, mock_job, interval_seconds=0.05, max_duration_seconds=2)
    assert manager.is_running(session) is True

    # 3회차 실행 후 완료될 때까지 대기
    await asyncio.sleep(0.25)
    assert call_count >= 3
    assert manager.is_running(session) is False


@pytest.mark.asyncio
async def test_polling_manager_cancels_previous_on_refresh():
    manager = PollingManager()
    cancelled = False

    async def first_job():
        nonlocal cancelled
        try:
            while True:
                await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            cancelled = True
            raise

    session = "test_refresh"
    # 1차 실행
    manager.start_polling(session, first_job, interval_seconds=0.05, max_duration_seconds=5, cancel_existing=True)
    first_task = manager._tasks.get(session)
    assert first_task is not None

    await asyncio.sleep(0.02)

    # 2차 실행 (사용자 새로고침 시뮬레이션: cancel_existing=True)
    async def second_job():
        return True

    manager.start_polling(session, second_job, interval_seconds=0.05, max_duration_seconds=5, cancel_existing=True)
    second_task = manager._tasks.get(session)

    # 이전 태스크가 취소 상태여야 하고 태스크 인스턴스가 달라야 함
    assert first_task != second_task
    # Python 3.11+에서는 cancel() 호출 직후 cancelling()이 True이며, sleep(0) 후 cancelled()가 됨
    assert first_task.cancelling() > 0 or first_task.cancelled() or first_task.done()

    await asyncio.sleep(0.05)
    assert first_task.cancelled() or first_task.done()
    assert cancelled is True
    assert manager.is_running(session) is False


@pytest.mark.asyncio
async def test_polling_manager_skips_when_cancel_existing_false():
    manager = PollingManager()

    async def endless_job():
        await asyncio.sleep(1)
        return False

    session = "test_skip"
    started_first = manager.start_polling(session, endless_job, interval_seconds=0.1, max_duration_seconds=2, cancel_existing=False)
    assert started_first is True

    # 동일 키로 재호출 시 cancel_existing=False -> 스킵되어야 함
    started_second = manager.start_polling(session, endless_job, interval_seconds=0.1, max_duration_seconds=2, cancel_existing=False)
    assert started_second is False

    manager.stop_polling(session)
    assert manager.is_running(session) is False


@pytest.mark.asyncio
async def test_polling_manager_timeout():
    manager = PollingManager()
    call_count = 0

    async def never_finish():
        nonlocal call_count
        call_count += 1
        return False

    session = "test_timeout"
    # 0.1초 타임아웃
    manager.start_polling(session, never_finish, interval_seconds=0.03, max_duration_seconds=0.1)
    await asyncio.sleep(0.2)

    # 타임아웃 경과 후 자동 종료 및 정리되어야 함
    assert manager.is_running(session) is False


@pytest.mark.asyncio
async def test_polling_manager_multiple_users_isolated():
    """사용자 A가 새로고침하여 태스크가 교체되어도, 사용자 B의 태스크는 영향 없이 독립 실행됨을 검증"""
    manager = PollingManager()

    user_a_counts = 0
    user_b_counts = 0
    user_a_cancelled = False

    async def user_a_job():
        nonlocal user_a_counts, user_a_cancelled
        try:
            while True:
                user_a_counts += 1
                await asyncio.sleep(0.04)
        except asyncio.CancelledError:
            user_a_cancelled = True
            raise

    async def user_b_job():
        nonlocal user_b_counts
        user_b_counts += 1
        return False

    # 1. 사용자 A와 사용자 B 각각 독립 폴링 시작
    manager.start_polling("user_token_A", user_a_job, interval_seconds=0.04, max_duration_seconds=5)
    manager.start_polling("user_token_B", user_b_job, interval_seconds=0.04, max_duration_seconds=5)

    assert manager.is_running("user_token_A") is True
    assert manager.is_running("user_token_B") is True

    await asyncio.sleep(0.06)

    # 2. 사용자 A만 페이지 새로고침 -> A의 태스크만 취소되고 새로 시작됨
    async def user_a_new_job():
        return True

    manager.start_polling("user_token_A", user_a_new_job, interval_seconds=0.04, max_duration_seconds=5)

    await asyncio.sleep(0.06)

    # 3. 사용자 A의 이전 태스크는 취소되었고, 사용자 B의 태스크는 취소되지 않고 여전히 실행 중이어야 함
    assert user_a_cancelled is True
    assert manager.is_running("user_token_B") is True  # B는 전혀 영향받지 않음!
    assert user_b_counts >= 2

    # 정리
    manager.stop_all()
    assert manager.is_running("user_token_B") is False


def test_make_client_session_key_ip_and_ua():
    """요청 IP와 User-Agent에 따라 클라이언트별 고유 키가 생성되는지 검증"""
    key1 = make_client_session_key("oauth", "192.168.0.10", "Mozilla/5.0 Chrome/120")
    key2 = make_client_session_key("oauth", "192.168.0.10", "Mozilla/5.0 Chrome/120")
    key_diff_ip = make_client_session_key("oauth", "192.168.0.11", "Mozilla/5.0 Chrome/120")
    key_diff_ua = make_client_session_key("oauth", "192.168.0.10", "Mozilla/5.0 Safari/605")

    # 동일 IP + 동일 UA는 동일한 세션 키
    assert key1 == key2
    # IP가 다르면 다른 세션 키
    assert key1 != key_diff_ip
    # UA가 다르면 다른 세션 키
    assert key1 != key_diff_ua
    # prefix와 IP가 포함되어 있는지 확인
    assert "oauth:192.168.0.10:" in key1


@pytest.mark.asyncio
async def test_polling_manager_supports_sync_callable():
    """동기 일반 함수(def)도 to_thread로 블로킹 없이 폴링 가능한지 검증"""
    manager = PollingManager()
    count = 0

    def sync_job():
        nonlocal count
        count += 1
        if count >= 2:
            return True
        return False

    session = "test_sync"
    manager.start_polling(session, sync_job, interval_seconds=0.03, max_duration_seconds=2)
    await asyncio.sleep(0.12)

    assert count >= 2
    assert manager.is_running(session) is False
