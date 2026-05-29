"""
HIK AI — WebSocket Server
Bridges the Python backend state to the Electron frontend via WebSockets.
"""

import asyncio
import json
import structlog
import websockets
from websockets.server import WebSocketServerProtocol

logger = structlog.get_logger(__name__)


class WebSocketServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 8765):
        self.host = host
        self.port = port
        self.clients: set[WebSocketServerProtocol] = set()
        self._server = None
        # Callbacks for incoming messages from the frontend (e.g. wake_trigger)
        self.callbacks = {}

    async def start(self):
        """Start the WebSocket server in the background."""
        logger.info("websocket.starting", host=self.host, port=self.port)
        self._server = await websockets.serve(self._handler, self.host, self.port)
        logger.info("websocket.started")

    async def stop(self):
        """Stop the WebSocket server."""
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            logger.info("websocket.stopped")

    async def _handler(self, websocket: WebSocketServerProtocol):
        """Handle new client connections."""
        self.clients.add(websocket)
        logger.info("websocket.client_connected", clients=len(self.clients))
        if "connect" in self.callbacks:
            if asyncio.iscoroutinefunction(self.callbacks["connect"]):
                asyncio.create_task(self.callbacks["connect"]())
            else:
                self.callbacks["connect"]()
        try:
            async for message in websocket:
                await self._handle_message(message)
        except websockets.exceptions.ConnectionClosedError:
            pass
        finally:
            self.clients.remove(websocket)
            logger.info("websocket.client_disconnected", clients=len(self.clients))

    async def _handle_message(self, message: str):
        """Parse and route incoming JSON messages from the UI."""
        try:
            data = json.loads(message)
            msg_type = data.get("type")
            payload = data.get("data", {})

            logger.debug("websocket.message_received", type=msg_type)

            if msg_type in self.callbacks:
                if asyncio.iscoroutinefunction(self.callbacks[msg_type]):
                    asyncio.create_task(self.callbacks[msg_type](payload))
                else:
                    self.callbacks[msg_type](payload)
        except Exception as e:
            logger.error("websocket.message_error", error=str(e))

    def on(self, msg_type: str, callback):
        """Register a callback for a specific message type."""
        self.callbacks[msg_type] = callback

    def broadcast(self, msg_type: str, data: dict):
        """Send a JSON message to all connected frontend clients."""
        if not self.clients:
            return

        payload = json.dumps({"type": msg_type, "data": data})
        # Use asyncio.create_task to avoid blocking the caller
        for client in list(self.clients):
            asyncio.create_task(self._safe_send(client, payload))

    async def _safe_send(self, client: WebSocketServerProtocol, payload: str):
        try:
            await client.send(payload)
        except Exception:
            pass
