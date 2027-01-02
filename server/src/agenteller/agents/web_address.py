"""A model behind a web address that follows OpenAI's API, such as llama-swap, Ollama or a hosted one.

It only chats: the model has no tools, and doesn't remember anything, so it's sent the whole chat every time.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit, urlunsplit

import httpx2
from pydantic import AfterValidator, BaseModel, StringConstraints

from agenteller.agents.agent import Agent, AgentLost, AgentProblem, Request, Text

CHECK_TIME = 10  # seconds
REPLY_TIME = httpx2.Timeout(10, read=600)  # loading a large model can take minutes before the first word
LONGEST_LINE = 1_000_000  # characters
MOST_MODELS = 1000
LONGEST_LIST = 5_000_000  # characters
LONGEST_ERROR = 300  # characters
IN_DOCKER = Path("/.dockerenv").exists()


def clean_url(text: str) -> str:
    """The address up to where `/models` and `/chat/completions` are added."""
    problem = "Enter an address such as http://localhost:11434/v1."
    try:
        url = urlsplit(text)
        url.port  # noqa: B018 - raises if it isn't a number
    except ValueError:
        raise ValueError(problem) from None
    if url.scheme not in ("http", "https") or not url.hostname or any(c.isspace() or not c.isprintable() for c in text):
        raise ValueError(problem)
    if url.username is not None or url.password is not None:
        raise ValueError("Leave the name and password out of the address. There's a separate field for an API key.")
    if url.query or url.fragment:
        raise ValueError("Leave out everything from the ? or # in the address.")
    path = url.path.rstrip("/").removesuffix("/chat/completions")
    return urlunsplit((url.scheme, url.netloc, path or "/v1", "", ""))


class ModelServer(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500), AfterValidator(clean_url)]
    key: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000, pattern=r"^[!-~]*$")] = ""
    """Empty if the server doesn't need one."""


class WebAddressSettings(ModelServer):
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def origin(url: str) -> tuple[str, str]:
    """Which server an address belongs to."""
    parts = urlsplit(url)
    return parts.scheme, parts.netloc.lower()


class WebAddressAgent(Agent):
    _client: httpx2.AsyncClient | None = None

    def _connect(self) -> httpx2.AsyncClient:
        settings = self.settings
        headers = {"Authorization": f"Bearer {settings['key']}"} if settings["key"] else {}
        # Redirects aren't followed and the computer's own settings aren't used, so the key only goes to this address.
        return httpx2.AsyncClient(
            base_url=settings["url"] + "/", headers=headers, timeout=CHECK_TIME, follow_redirects=False, trust_env=False
        )

    async def start(self) -> None:
        self._client = self._connect()
        try:
            response = await self._client.get("models")
            if response.status_code in (403, 404, 405):
                # Some servers have no list of models, and some keys may only chat. Without a model this asks for nothing.
                response = await self._client.post("chat/completions", json={})
                if response.status_code in (400, 422):
                    return
        except httpx2.HTTPError as error:
            raise AgentProblem(self._why(error)) from error
        if response.status_code == 404:
            raise AgentProblem(f"{self._server} answers, but not at this address. It usually ends with /v1.")
        if not response.is_success:
            raise AgentProblem(self._refusal(response.status_code, response.text))

    async def models(self) -> list[str]:
        """The names of the models the server has, for choosing one. Needs no start."""
        async with self._connect() as client:
            try:
                async with client.stream("GET", "models") as response:
                    text = await _start_of(response, LONGEST_LIST)
            except httpx2.HTTPError as error:
                raise AgentProblem(self._why(error)) from error
        if response.status_code in (404, 405):
            raise AgentProblem(f"{self._server} has no list of models at this address. Check the address, or type the name.")
        if not response.is_success:
            raise AgentProblem(self._refusal(response.status_code, text))
        try:
            models = json.loads(text)["data"]
            names = {model["id"] for model in models if isinstance(model["id"], str)}
        except (ValueError, KeyError, TypeError):
            raise AgentProblem(f"{self._server} didn't send a list of models. Type the name instead.") from None
        return sorted(names, key=str.lower)[:MOST_MODELS]

    async def stop(self) -> None:
        client, self._client = self._client, None
        if client:
            await client.aclose()

    async def reply(self, request: Request) -> AsyncIterator[Text]:
        if not self._client:
            raise AgentProblem("The model can't be reached right now.")
        body = {"model": self.settings["model"], "messages": to_messages(request), "stream": True}
        has_text = False
        try:
            async with self._client.stream("POST", "chat/completions", json=body, timeout=REPLY_TIME) as response:
                if not response.is_success:
                    raise AgentProblem(self._refusal(response.status_code, await _start_of(response)))
                async for text in self._pieces(response):
                    has_text = True
                    yield Text(text)
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
            raise AgentLost(self._why(error)) from error
        except httpx2.ReadTimeout as error:
            raise AgentProblem("The model took too long to answer.") from error
        except httpx2.HTTPError as error:
            raise AgentProblem("The connection to the model broke before the reply was done.") from error
        if not has_text:
            raise AgentProblem("The model sent an empty reply.")

    async def _pieces(self, response: httpx2.Response) -> AsyncIterator[str]:
        """The text in a stream of server-sent events."""
        is_done = False
        async for line in _lines(response):
            if not line.startswith("data:"):
                continue
            data = line.removeprefix("data:").strip()
            if data == "[DONE]":
                return
            try:
                event = json.loads(data)
            except ValueError:
                raise AgentProblem("The model sent something Agenteller doesn't understand.") from None
            if not isinstance(event, dict):
                continue
            if event.get("error"):
                raise AgentProblem(self._refusal(None, data))
            for choice in (event.get("choices") or [])[:1]:
                if text := (choice.get("delta") or {}).get("content"):
                    yield text
                is_done = is_done or bool(choice.get("finish_reason"))
        if not is_done:
            raise AgentProblem("The connection to the model broke before the reply was done.")

    # What the user is told

    @property
    def _server(self) -> str:
        return urlsplit(self.settings["url"]).netloc

    def _why(self, error: Exception) -> str:
        if isinstance(error, httpx2.TimeoutException):
            return f"{self._server} didn't answer in time."
        if "CERTIFICATE" in str(error).upper():
            return f"{self._server} has a certificate that isn't trusted."
        if IN_DOCKER and urlsplit(self.settings["url"]).hostname in ("localhost", "127.0.0.1", "::1"):
            return f"Nothing answers at {self._server}. Agenteller runs in Docker, where this computer is called host.docker.internal."
        return f"Nothing answers at {self._server}."

    def _refusal(self, status: int | None, body: str) -> str:
        if status in (401, 403):
            return f"{self._server} refused the API key." if self.settings["key"] else f"{self._server} needs an API key."
        if status is not None and 300 <= status < 400:
            return f"{self._server} points to another address. Enter that one instead."
        if status == 429:
            return f"{self._server} says there were too many requests, or the account has no credit left."
        said = _error_text(body)
        if key := self.settings["key"]:
            said = said.replace(key, "…")
        where = f"{self._server} answered with error {status}" if status else f"{self._server} reported an error"
        return f"{where}: {said}" if said else f"{where}."


def to_messages(request: Request) -> list[dict[str, str]]:
    """The chat as the API wants it: starting with the user, then taking turns, which some models insist on."""
    messages: list[dict[str, str]] = []
    for sender, text in [*((turn.sender, turn.text) for turn in request.history), ("user", request.text)]:
        role = "user" if sender == "user" else "assistant"
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += "\n\n" + text
        elif messages or role == "user":
            messages.append({"role": role, "content": text})
    return messages


async def _lines(response: httpx2.Response) -> AsyncIterator[str]:
    """Like `aiter_lines`, but only splits where the format does, and never collects an endless line."""
    rest = ""
    async for part in response.aiter_text():
        *lines, rest = (rest + part).split("\n")
        for line in lines:
            yield line
        if len(rest) > LONGEST_LINE:
            raise AgentProblem("The model sent something Agenteller doesn't understand.")
    if rest:
        yield rest


async def _start_of(response: httpx2.Response, most: int = 10_000) -> str:
    text = ""
    async for part in response.aiter_text():
        text += part
        if len(text) > most:
            break
    return text


def _error_text(body: str) -> str:
    """The message in an error. Anything else, such as a web page, isn't worth showing."""
    try:
        error = json.loads(body)
    except ValueError:
        return ""
    if isinstance(error, list) and error:  # Google's are in a list
        error = error[0]
    if isinstance(error, dict):
        error = error.get("error") or error.get("message") or error.get("detail")
    if isinstance(error, dict):
        error = error.get("message")
    text = " ".join(error.split()) if isinstance(error, str) else ""
    return text if len(text) <= LONGEST_ERROR else text[:LONGEST_ERROR] + "…"
