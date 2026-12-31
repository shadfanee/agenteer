"""Puts the server together: the web console, and the port that devices connect to."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response
from starlette.routing import WebSocketRoute
from starlette.types import Scope
from starlette.websockets import WebSocket

from agenteller.access import certificate
from agenteller.access.gate import Gate
from agenteller.access.login import FailedLogins
from agenteller.agents.registry import Agents
from agenteller.chats.store import ChatStore
from agenteller.chats.sync import Chats, Devices
from agenteller.connection import Connection
from agenteller.console import create_console, only_this_site
from agenteller.database import Database
from agenteller.settings import make_private
from agenteller.signin import create_sign_in

# Only this computer can open the console. In Docker, compose.yaml takes care of that instead.
HOST = "127.0.0.1"
WEB_FOLDER = Path(__file__).parents[3] / "web" / "build"


class Host:
    """Everything the console and the devices share."""

    def __init__(self, folder: Path, port: int, address: str) -> None:
        """`address` is what devices use to reach the server, until the user changes it in the console."""
        make_private(folder)
        self.port = port
        self._first_address = address
        self.certificate = certificate.load_or_create(folder / "certificate.pem")
        self.database = Database(folder / "agenteller.db")
        self.gate = Gate()
        self.failed_logins = FailedLogins()
        self.devices = Devices()
        self.agents = Agents(self.database, self._agent_state_changed)
        store = ChatStore(self.database)
        store.interrupt_all()
        self.chats = Chats(store, self.agents, self.devices)

    @property
    def address(self) -> str:
        return self.database.meta("address") or self._first_address

    def set_address(self, address: str) -> None:
        if address != self.address:
            detail = f"It was {self.address}. New invites use the new one."
            self.database.log(f"Server address changed to {address}", None, "device", detail)
        self.database.set_meta("address", address)
        for agent in self.agents.all():
            self.send_profile(agent["id"])

    def agent_address(self, agent) -> str:
        return f"{self.address}/{agent['path']}"

    def profile(self, agent) -> dict:
        """An agent as devices see it."""
        metadata = {"name": agent["name"], "address": self.agent_address(agent)}
        if agent["photo_id"]:
            metadata["photo_id"] = agent["photo_id"]
        return {"id": agent["id"], "metadata": metadata}

    def send_profile(self, agent_id: str) -> None:
        self.devices.send(agent_id, {"type": "agent", "agent": self.profile(self.agents.find(agent_id))})

    def _agent_state_changed(self, agent_id: str, state: str) -> None:
        if state == "offline":
            self.chats.interrupt(agent_id)
        self.devices.send(agent_id, {"type": "status", "agent_state": state})

    def start(self) -> None:
        self.agents.start_all()

    async def stop(self) -> None:
        self.chats.interrupt()
        await self.agents.stop_all()


class Console(StaticFiles):
    """The console's files. Pages that aren't files, such as one agent's, get 200.html, which draws them in the browser."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            is_page = path.split("/")[0] not in ("api", "_app") and "." not in path
            if error.status_code != 404 or not is_page:
                raise
            return await super().get_response("200.html", scope)


def create_app(host: Host, web_folder: Path = WEB_FOLDER) -> FastAPI:
    """The web console."""
    app = FastAPI(title="Agenteller", docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(only_this_site)
    # Stops other websites from reaching the console by pointing their own name at this computer.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", HOST])
    app.include_router(create_sign_in(host))
    app.include_router(create_console(host))
    app.mount("/", Console(directory=web_folder, html=True))
    return app


def create_device_app(host: Host) -> Starlette:
    """What devices connect to. Each agent has its own path."""

    async def connect(socket: WebSocket) -> None:
        await Connection(socket, host).run()

    return Starlette(routes=[WebSocketRoute("/{path:path}", connect)])
