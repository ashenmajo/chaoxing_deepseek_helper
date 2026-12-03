import asyncio
from typing import List
from fastapi import WebSocket

class ConnectionManager:
    """Manages active WebSocket connections and broadcasts events."""
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self.loop: asyncio.AbstractEventLoop = None

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_async(self, data: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_json(data)
            except Exception:
                self.disconnect(connection)

    def broadcast(self, event_type: str, payload: dict):
        """Thread-safe broadcast from worker thread to async WebSocket clients."""
        if self.loop and self.loop.is_running():
            msg = {"type": event_type, "data": payload}
            asyncio.run_coroutine_threadsafe(self.broadcast_async(msg), self.loop)

manager = ConnectionManager()
