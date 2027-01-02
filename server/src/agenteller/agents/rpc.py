"""JSON-RPC 2.0 in both directions, which is what the Agent Client Protocol is made of."""

import asyncio
import contextlib
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable

METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603
log = logging.getLogger(__name__)


class PipeClosed(Exception):
    """The other side is gone. The text says why, for the user."""


class RpcError(Exception):
    """The other side answered with an error."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class Pipe(ABC):
    """Carries whole messages to and from a program, wherever it runs."""

    folder: str = "/"
    """Where the program works, as an absolute path on its own computer."""
    asking_mode: str = ""
    """The program's mode in which it asks before it does something, if it also has others."""

    @abstractmethod
    async def send(self, message: dict) -> None: ...

    @abstractmethod
    async def receive(self) -> dict:
        """Raises `PipeClosed` once there is nothing more to come."""

    @abstractmethod
    async def close(self) -> None:
        """Can be called twice."""


class Rpc:
    """`on_notification` and `on_request` get a method and its parameters, in the order they arrive.

    `on_request` returns the result, or raises `RpcError`. Neither may wait, so nothing overtakes anything else.
    """

    def __init__(
        self,
        pipe: Pipe,
        on_notification: Callable[[str, dict], None],
        on_request: Callable[[str, dict], dict],
    ) -> None:
        self._pipe = pipe
        self._on_notification = on_notification
        self._on_request = on_request
        self._answers: dict[int, asyncio.Future] = {}
        self._last_id = 0
        self._closed: PipeClosed | None = None

    async def run(self) -> None:
        """Passes on what arrives, until the pipe closes. Then it raises `PipeClosed`."""
        try:
            while True:
                await self._handle(await self._pipe.receive())
        except PipeClosed as closed:
            self._closed = closed
            raise
        finally:
            self._closed = self._closed or PipeClosed("The connection was closed.")
            for answer in self._answers.values():
                if not answer.done():
                    answer.set_exception(self._closed)
                    answer.exception()  # nobody may be waiting for it anymore, which is fine

    async def request(self, method: str, params: dict, seconds: float | None = None) -> dict:
        """Raises `RpcError`, `PipeClosed`, or `TimeoutError` if there is no answer in time."""
        if self._closed:
            raise self._closed
        self._last_id += 1
        request_id = self._last_id
        answer = self._answers[request_id] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(seconds):
                await self._pipe.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
                return await answer
        finally:
            del self._answers[request_id]

    async def notify(self, method: str, params: dict) -> None:
        """Does nothing if the other side is gone."""
        with contextlib.suppress(PipeClosed):
            await self._pipe.send({"jsonrpc": "2.0", "method": method, "params": params})

    async def _handle(self, message: dict) -> None:
        method, params = message.get("method"), message.get("params")
        params = params if isinstance(params, dict) else {}
        if not isinstance(method, str):
            self._answered(message)
        elif "id" not in message:
            try:
                self._on_notification(method, params)
            except Exception:
                log.exception("A notification wasn't understood: %s", method)
        else:
            reply = {"jsonrpc": "2.0", "id": message["id"]}
            try:
                reply["result"] = self._on_request(method, params)
            except RpcError as error:
                reply["error"] = {"code": error.code, "message": str(error)}
            except Exception:
                log.exception("A request wasn't understood: %s", method)
                reply["error"] = {"code": INTERNAL_ERROR, "message": "Internal error"}
            await self._pipe.send(reply)

    def _answered(self, message: dict) -> None:
        request_id = message.get("id")
        answer = self._answers.get(request_id) if isinstance(request_id, int) else None
        if not answer or answer.done():
            return
        error, result = message.get("error"), message.get("result")
        if error is not None:
            error = error if isinstance(error, dict) else {}
            code, text = error.get("code"), error.get("message")
            answer.set_exception(RpcError(code if isinstance(code, int) else INTERNAL_ERROR, text if isinstance(text, str) else ""))
        else:
            answer.set_result(result if isinstance(result, dict) else {})
