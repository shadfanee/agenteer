"""What the web console can ask for and change."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, StringConstraints, ValidationError

from agenteller import installer
from agenteller.access import computers, devices, invites, password
from agenteller.agents.agent import AgentProblem
from agenteller.agents.registry import LARGEST_PHOTO, NameTaken
from agenteller.agents.rpc import PipeClosed
from agenteller.agents.web_address import ModelServer, WebAddressAgent, WebAddressSettings, origin
from agenteller.database import LogKind
from agenteller.signin import signed_in_only

if TYPE_CHECKING:
    from agenteller.server import Host

RECENT_LOGS = 5
LOGS_PER_PAGE = 25


class NewConnection(BaseModel):
    """A web address for an agent that has one. Without a key, the saved one is kept."""

    url: str
    model: str
    key: str | None = None


class ModelSearch(BaseModel):
    """Where to look for models. For an agent that has a key already, it can be left out."""

    url: str
    key: str | None = None
    agent_id: str | None = None


Folder = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class NewFolder(BaseModel):
    folder: Folder


class NewProgram(BaseModel):
    """An agent that a connector opens on its computer."""

    computer: str
    program: str
    folder: Folder


class NewAgent(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    connection: Literal["pretend", "address", "program"]
    settings: NewConnection | None = None
    program: NewProgram | None = None


class AgentName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class Password(BaseModel):
    password: str


class PasswordsAllowed(BaseModel):
    allowed: bool


class ServerAddress(BaseModel):
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[A-Za-z0-9.-]+:[0-9]{1,5}$")]


def create_console(host: "Host") -> APIRouter:
    """Every request here needs a session. The few that don't are in signin.py."""
    api = APIRouter(prefix="/api", dependencies=[Depends(signed_in_only(host))])

    def existing(agent_id: str):
        agent = host.agents.find(agent_id)
        if not agent:
            raise HTTPException(404, "There is no such agent.")
        return agent

    @api.get("/state")
    async def state() -> dict:
        """Everything the console shows."""
        return {
            "server": {
                "address": host.address,
                "port": host.port,
                "allowsPasswords": password.is_allowed(host.database),
            },
            "agents": [_agent(host, agent) for agent in host.agents.all()],
            "devices": [
                {
                    "id": row["id"],
                    "agentId": row["agent_id"],
                    "name": row["name"],
                    "ip": row["ip"],
                    "added": row["added"],
                    "lastConnected": row["last_connected"],
                    "isOnline": host.devices.is_connected(row["agent_id"], row["id"]),
                }
                for row in host.database.all("SELECT * FROM devices ORDER BY added, rowid")
            ],
            "computers": [_computer(host, row) for row in host.database.all("SELECT * FROM computers ORDER BY added, rowid")],
            "logs": [
                _log(row) for row in host.database.all("SELECT * FROM logs ORDER BY id DESC LIMIT ?", RECENT_LOGS)
            ],
        }

    @api.get("/logs")
    async def logs(
        page: Annotated[int, Query(ge=1, le=100_000)] = 1,
        agent: str | None = None,
        kind: LogKind | None = None,
        search: Annotated[str, Query(max_length=200)] = "",
    ) -> dict:
        """One page of the logs that match every filter, newest first."""
        matches = """FROM logs WHERE (?1 IS NULL OR agent_id = ?1) AND (?2 IS NULL OR kind = ?2)
                     AND instr(lower(text || ' ' || detail), lower(?3)) > 0"""
        filters = [agent, kind, search.strip()]
        rows = host.database.all(
            f"SELECT * {matches} ORDER BY id DESC LIMIT ?4 OFFSET ?5", *filters, LOGS_PER_PAGE, (page - 1) * LOGS_PER_PAGE
        )
        total = host.database.one(f"SELECT COUNT(*) AS total {matches}", *filters)["total"]
        return {"logs": [_log(row) for row in rows], "total": total, "perPage": LOGS_PER_PAGE}

    @api.put("/server/address", status_code=204)
    async def set_address(new: ServerAddress) -> None:
        await host.set_address(new.address)

    @api.put("/server/passwords", status_code=204)
    async def allow_passwords(new: PasswordsAllowed) -> None:
        if new.allowed != password.is_allowed(host.database):
            password.allow(host.database, new.allowed)
            text = f"Adding devices with a password was turned {'on' if new.allowed else 'off'}"
            detail = "Agents' passwords work again." if new.allowed else "Only invites work now. Devices already added stay added."
            host.database.log(text, None, "security", detail)

    @api.post("/agents", status_code=201)
    async def add_agent(new: NewAgent) -> dict[str, str]:
        settings = {}
        if new.connection == "address":
            if not new.settings:
                raise HTTPException(422, "Enter the address and the model.")
            settings = _checked(WebAddressSettings, url=new.settings.url, model=new.settings.model, key=new.settings.key or "")
        elif new.connection == "program":
            settings = _offered(host, new.program)
        try:
            return {"id": host.agents.add(new.name, new.connection, settings)}
        except NameTaken:
            raise HTTPException(409, "Another agent already has this name.") from None

    @api.patch("/agents/{agent_id}", status_code=204)
    async def rename_agent(agent_id: str, new: AgentName) -> None:
        existing(agent_id)
        try:
            host.agents.rename(agent_id, new.name)
        except NameTaken:
            raise HTTPException(409, "Another agent already has this name.") from None
        host.send_profile(agent_id)

    def key_for(agent_id: str, url: str, key: str | None) -> str:
        """The new key, or the saved one if there is none."""
        if key is not None:
            return key
        saved = host.agents.settings(agent_id)
        if saved["key"] and origin(_checked(ModelServer, url=url)["url"]) != origin(saved["url"]):
            # Otherwise someone at the console could have the key sent to a server of their own.
            raise HTTPException(422, "Enter the API key again, because the address is on another server.")
        return saved["key"]

    @api.post("/models")
    async def models(search: ModelSearch) -> list[str]:
        """What a server offers, for choosing a model."""
        key = search.key or ""
        if search.agent_id and existing(search.agent_id)["connection"] == "address":
            key = key_for(search.agent_id, search.url, search.key)
        try:
            return await WebAddressAgent("", _checked(ModelServer, url=search.url, key=key), lambda state: None).models()
        except AgentProblem as problem:
            raise HTTPException(422, str(problem)) from None

    @api.put("/agents/{agent_id}/connection", status_code=204)
    async def change_connection(agent_id: str, new: NewConnection) -> None:
        if existing(agent_id)["connection"] != "address":
            raise HTTPException(409, "This agent has no address to change.")
        settings = _checked(WebAddressSettings, url=new.url, model=new.model, key=key_for(agent_id, new.url, new.key))
        await host.agents.change_settings(agent_id, settings)

    @api.put("/agents/{agent_id}/folder", status_code=204)
    async def change_folder(agent_id: str, new: NewFolder) -> None:
        if existing(agent_id)["connection"] != "program":
            raise HTTPException(409, "This agent has no folder.")
        await host.agents.change_settings(agent_id, host.agents.settings(agent_id) | {"folder": new.folder})

    @api.delete("/agents/{agent_id}", status_code=204)
    async def remove_agent(agent_id: str) -> None:
        existing(agent_id)
        await host.agents.remove(agent_id)
        host.devices.close(agent_id)

    @api.post("/agents/{agent_id}/start", status_code=204)
    async def start_agent(agent_id: str) -> None:
        existing(agent_id)
        host.agents.start(agent_id)

    @api.post("/agents/{agent_id}/stop", status_code=204)
    async def stop_agent(agent_id: str) -> None:
        existing(agent_id)
        await host.agents.stop(agent_id)

    @api.get("/agents/{agent_id}/photo/{photo_id}")
    async def photo(agent_id: str, photo_id: str) -> Response:
        agent = existing(agent_id)
        if not agent["photo"] or agent["photo_id"] != photo_id:
            raise HTTPException(404, "There is no such photo.")
        headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
        return Response(agent["photo"], media_type="image/jpeg", headers=headers)

    @api.put("/agents/{agent_id}/photo", status_code=204)
    async def set_photo(agent_id: str, request: Request) -> None:
        existing(agent_id)
        data = b""
        async for part in request.stream():
            data += part
            if len(data) > LARGEST_PHOTO:
                raise HTTPException(413, "That photo is too large.")
        if not data.startswith(b"\xff\xd8\xff"):
            raise HTTPException(422, "The photo has to be a JPEG.")
        host.agents.set_photo(agent_id, data)
        host.send_profile(agent_id)

    @api.delete("/agents/{agent_id}/photo", status_code=204)
    async def remove_photo(agent_id: str) -> None:
        existing(agent_id)
        host.agents.set_photo(agent_id, None)
        host.send_profile(agent_id)

    @api.post("/agents/{agent_id}/invites", status_code=201)
    async def invite(agent_id: str) -> dict:
        agent = existing(agent_id)
        token = invites.create(
            host.database, agent_id, agent["name"], host.agent_address(agent), host.certificate.fingerprint
        )
        detail = f"It adds one device and lasts {invites.LIFETIME // 60} minutes."
        host.database.log("Invite created", agent_id, "security", detail)
        return {"token": token, "lifetime": invites.LIFETIME}

    @api.put("/agents/{agent_id}/password", status_code=204)
    async def set_password(agent_id: str, new: Password) -> None:
        agent = existing(agent_id)
        if problem := password.problem(new.password, agent["name"]):
            raise HTTPException(422, problem)
        await password.save(host.database, agent_id, new.password)
        if agent["password_hash"]:
            host.database.log("Password changed", agent_id, "security", "Devices already added stay added.")
        else:
            host.database.log("Password set", agent_id, "security", "Devices can be added with it from now on.")

    @api.delete("/agents/{agent_id}/password", status_code=204)
    async def turn_off_password(agent_id: str) -> None:
        existing(agent_id)
        password.turn_off(host.database, agent_id)
        host.database.log("Password turned off", agent_id, "security", "Devices already added stay added.")

    @api.post("/computers/codes", status_code=201)
    async def computer_code() -> dict:
        code = computers.create_code(host.database, host.connector_addresses, host.certificate.fingerprint)
        detail = f"It links one computer and lasts {computers.LIFETIME // 60} minutes."
        host.database.log("Code for a computer created", None, "security", detail)
        here, *other = host.connector_addresses
        return {
            "code": code,
            "lifetime": computers.LIFETIME,
            "here": installer.lines(host, here, code),
            "elsewhere": installer.lines(host, other[0], code) if other else None,
        }

    @api.post("/computers/{computer_id}/programs/{program_id}/setup", status_code=202)
    async def set_up_program(computer_id: str, program_id: str) -> None:
        link = host.computers.link(computer_id)
        program = link and next((program for program in link.programs if program.id == program_id), None)
        if not program or not program.can_set_up:
            raise HTTPException(409, "This can't be set up from here.")
        try:
            await link.set_up(program_id)
        except PipeClosed as closed:
            raise HTTPException(409, str(closed)) from None
        host.database.log(f"Setting up {program.name} on {link.name}", None, "device", "Its adapter is downloaded there.")

    @api.delete("/computers/{computer_id}", status_code=204)
    async def remove_computer(computer_id: str) -> None:
        computer = host.database.one("SELECT * FROM computers WHERE id = ?", computer_id)
        if not computer:
            raise HTTPException(404, "There is no such computer.")
        await host.computers.remove(computer_id)
        detail = "It can't connect until it's linked again. Agents on it can't be reached."
        host.database.log(f"The computer {computer['name']} was removed", None, "security", detail)

    @api.delete("/devices/{device_id}", status_code=204)
    async def remove_device(device_id: str) -> None:
        device = host.database.one("SELECT * FROM devices WHERE id = ?", device_id)
        if not device:
            raise HTTPException(404, "There is no such device.")
        devices.remove(host.database, device_id)
        host.devices.close(device["agent_id"], device_id)
        detail = "It can't connect until it's added again."
        host.database.log(f"{device['name']} was removed", device["agent_id"], "device", detail)

    return api


def _log(row) -> dict:
    return {
        "id": row["id"],
        "date": row["date"],
        "text": row["text"],
        "detail": row["detail"],
        "agentId": row["agent_id"],
        "kind": row["kind"],
    }


def _checked(kind: type[ModelServer], **settings: str) -> dict:
    try:
        return kind(**settings).model_dump()
    except ValidationError as error:
        problem = error.errors()[0]
        texts = {"model": "Enter the name of the model.", "key": "That isn't an API key."}
        text = texts.get(problem["loc"][0]) or str(problem.get("ctx", {}).get("error", "That address is too long."))
        raise HTTPException(422, text) from None


def _offered(host: "Host", new: NewProgram | None) -> dict:
    """The settings for an agent, if its computer really has it."""
    link = new and host.computers.link(new.computer)
    if not link:
        raise HTTPException(422, "Choose a computer that's connected.")
    program = next((program for program in link.programs if program.id == new.program), None)
    if not program:
        raise HTTPException(422, f"{link.name} doesn't have that agent.")
    if program.problem:
        raise HTTPException(422, program.problem)
    return {"computer": new.computer, "program": new.program, "folder": new.folder}


def _computer(host: "Host", row) -> dict:
    link = host.computers.link(row["id"])
    return {
        "id": row["id"],
        "name": row["name"],
        "ip": row["ip"],
        "added": row["added"],
        "lastConnected": row["last_connected"],
        "isOnline": link is not None,
        "programs": [program.model_dump() for program in link.programs] if link else [],
    }


def _program(host: "Host", agent) -> dict | None:
    """Where an agent runs, if a connector opens it."""
    if agent["connection"] != "program":
        return None
    settings = host.agents.settings(agent["id"])
    row = host.database.one("SELECT name FROM computers WHERE id = ?", settings["computer"])
    return {"computer": row["name"] if row else "", "program": settings["program"], "folder": settings["folder"]}


def _settings(host: "Host", agent) -> dict | None:
    """What the console may show of an agent's settings: everything but the key."""
    if agent["connection"] != "address":
        return None
    settings = host.agents.settings(agent["id"])
    return {"url": settings["url"], "model": settings["model"], "hasKey": bool(settings["key"])}


def _agent(host: "Host", agent) -> dict:
    replies = host.chats.replies(agent["id"])
    newest = max(replies, key=lambda reply: reply.started, default=None)
    return {
        "id": agent["id"],
        "name": agent["name"],
        "connection": agent["connection"],
        "settings": _settings(host, agent),
        "program": _program(host, agent),
        "isOn": bool(agent["is_on"]),
        "state": host.agents.state(agent["id"]),
        "problem": host.agents.problem(agent["id"]),
        "address": host.agent_address(agent),
        "hasPassword": agent["password_hash"] is not None,
        "photoId": agent["photo_id"],
        "reply": newest
        and {
            "chat": newest.chat_title,
            "device": newest.device_name,
            "started": datetime.fromtimestamp(newest.started, UTC).isoformat(),
        },
    }


async def only_this_site(request: Request, call_next) -> Response:
    """Stops other websites open in the same browser from changing anything here."""
    origin = request.headers.get("origin")
    if origin and request.method not in ("GET", "HEAD") and urlsplit(origin).netloc != request.headers.get("host"):
        return Response("Not from this site", 403)
    return await call_next(request)
