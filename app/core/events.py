import asyncio
import json
from typing import Set, Dict, Any

class StatsEventBroadcaster:
    """
    트래킹 이벤트 수집 시 실시간 SSE(Server-Sent Events) 구독 클라이언트로 통보하는 브로드캐스터
    """
    def __init__(self):
        self._listeners: Set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        queue = asyncio.Queue()
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue):
        self._listeners.discard(queue)

    async def broadcast(self, data: Dict[str, Any]):
        for queue in list(self._listeners):
            try:
                queue.put_nowait(data)
            except Exception:
                pass

stats_broadcaster = StatsEventBroadcaster()
