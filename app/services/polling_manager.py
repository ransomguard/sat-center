"""
범용 비동기 백그라운드 폴링 작업 관리 모듈.

특정 세션/토큰 키를 기준으로 주기적인 비동기 작업을 백그라운드 태스크로 실행하며,
사용자 재접속/새로고침 시 중복 실행 방지 및 이전 태스크 취소(cancel)를 안전하게 처리합니다.
"""
import asyncio
import hashlib
import inspect
import logging
from typing import Dict, Optional, Callable, Awaitable, Union

logger = logging.getLogger(__name__)


def make_client_session_key(prefix: str, client_ip: str, user_agent: Optional[str] = None) -> str:
    """
    요청 IP + User-Agent 기반의 고유 세션 키 생성.
    공용 토큰이나 토큰이 개별 사용자 식별용이 아닐 때 클라이언트(IP+UA)별로 작업을 안전하게 분리합니다.
    """
    clean_ip = (client_ip or "127.0.0.1").strip()
    clean_ua = (user_agent or "unknown").strip()
    ua_hash = hashlib.sha256(clean_ua.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:{clean_ip}:{ua_hash}"


class PollingManager:
    """
    세션 키 기반 비동기 백그라운드 폴링 작업 매니저.
    """

    def __init__(self):
        # session_key -> asyncio.Task
        self._tasks: Dict[str, asyncio.Task] = {}

    def is_running(self, session_key: str) -> bool:
        """해당 세션 키의 폴링 태스크가 현재 실행 중인지 확인."""
        task = self._tasks.get(session_key)
        return bool(task and not task.done())

    def start_polling(
        self,
        session_key: str,
        poll_fn: Union[Callable[[], Awaitable[bool]], Callable[[], bool]],
        interval_seconds: int = 5,
        max_duration_seconds: int = 300,
        cancel_existing: bool = True,
    ) -> bool:
        """
        주기적으로 실행할 비동기 폴링 태스크를 등록합니다.

        :param session_key: 세션/토큰 식별자 (IP+UA 기반 또는 토큰)
        :param poll_fn: 매 주기마다 호출되는 함수(비동기 코루틴 또는 동기 함수). True를 반환하면 작업 완료로 판단하고 폴링 종료.
        :param interval_seconds: 실행 간격(초)
        :param max_duration_seconds: 최대 실행 시간(초, 타임아웃)
        :param cancel_existing: True이면 기존 실행 중인 태스크를 취소하고 재시작, False이면 기존 작업 유지
        :return: 새로 태스크가 시작되었으면 True, 기존 작업 유지로 스킵되었으면 False
        """
        if self.is_running(session_key):
            if not cancel_existing:
                logger.debug(f"[PollingManager] {session_key} 작업이 이미 진행 중이므로 신규 태스크를 시작하지 않습니다.")
                return False
            # 이전 태스크 취소 후 새로 시작
            self.stop_polling(session_key)

        task = asyncio.create_task(
            self._polling_loop(
                session_key=session_key,
                poll_fn=poll_fn,
                interval_seconds=interval_seconds,
                max_duration_seconds=max_duration_seconds,
            )
        )
        self._tasks[session_key] = task
        logger.debug(f"[PollingManager] {session_key} 백그라운드 폴링 태스크 시작됨.")
        return True

    def stop_polling(self, session_key: str) -> bool:
        """실행 중인 특정 세션 키의 폴링 태스크를 취소 및 중단."""
        task = self._tasks.get(session_key)
        if task and not task.done():
            task.cancel()
            logger.debug(f"[PollingManager] {session_key} 태스크 취소 요청됨.")
            self._tasks.pop(session_key, None)
            return True
        self._tasks.pop(session_key, None)
        return False

    def stop_all(self) -> None:
        """모든 실행 중인 폴링 태스크 일괄 중단 (서버 종료 시 등)."""
        for session_key, task in list(self._tasks.items()):
            if not task.done():
                task.cancel()
        self._tasks.clear()

    async def _polling_loop(
        self,
        session_key: str,
        poll_fn: Union[Callable[[], Awaitable[bool]], Callable[[], bool]],
        interval_seconds: int,
        max_duration_seconds: int,
    ) -> None:
        elapsed = 0
        try:
            while elapsed < max_duration_seconds:
                try:
                    # 사용자 전달 주기 함수 실행 (동기/비동기 모두 지원, True 반환 시 완료)
                    if inspect.iscoroutinefunction(poll_fn):
                        is_finished = await poll_fn()
                    else:
                        is_finished = await asyncio.to_thread(poll_fn)

                    # 동기 래퍼 내에서 비동기 코루틴 객체를 그대로 반환한 경우에도 안전하게 await
                    if inspect.iscoroutine(is_finished):
                        is_finished = await is_finished

                    if is_finished:
                        logger.debug(f"[PollingManager] {session_key} 작업 완료로 폴링 루프 종료.")
                        break
                except Exception as e:
                    logger.warning(f"[PollingManager] {session_key} 폴링 실행 중 예외 발생: {e}")

                await asyncio.sleep(interval_seconds)
                elapsed += interval_seconds

        except asyncio.CancelledError:
            logger.debug(f"[PollingManager] {session_key} 태스크가 정상 취소되었습니다.")
            raise
        finally:
            # 정상 종료, 예외, 취소 시 딕셔너리에서 자동 정리
            if self._tasks.get(session_key) is asyncio.current_task():
                self._tasks.pop(session_key, None)


# 전역 싱글톤 인스턴스
polling_manager = PollingManager()

