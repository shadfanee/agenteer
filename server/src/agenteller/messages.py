"""The messages a device can send, as described in docs/protocol.md."""

import json
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, ValidationError

from agenteller.encoding import from_base64url

ID = Annotated[UUID, AfterValidator(str)]  # always lowercase, however it was sent
Binary = Annotated[bytes, BeforeValidator(lambda text: from_base64url(text) if isinstance(text, str) else None)]


Exactly32 = Annotated[Binary, Field(min_length=32, max_length=32)]


class PasswordProof(BaseModel):
    nonce: Exactly32
    proof: Exactly32


class Login(BaseModel):
    public_key: Binary
    signature: Binary
    invite: Binary | None = None
    password: PasswordProof | None = None


class Preview(BaseModel):
    invite: Binary | None = None
    password: PasswordProof | None = None


class Hello(BaseModel):
    version: int
    device: str = Field(min_length=1, max_length=100)
    store_id: ID | None = None
    last_change: int | None = None


class PhotoRequest(BaseModel):
    photo_id: str


class HistoryRequest(BaseModel):
    conversation_id: ID
    before: ID | None = None
    limit: int = Field(default=100, ge=1, le=100)


class Rename(BaseModel):
    conversation_id: ID
    title: str = Field(min_length=1, max_length=200)


class Pin(BaseModel):
    conversation_id: ID
    is_pinned: bool


class Delete(BaseModel):
    conversation_id: ID


class UserMessage(BaseModel):
    conversation_id: ID
    message_id: ID
    text: str = Field(min_length=1, max_length=100_000)


class Cancel(BaseModel):
    conversation_id: ID
    message_id: ID


class Retry(BaseModel):
    conversation_id: ID
    message_id: ID


TYPES: dict[str, type[BaseModel]] = {
    "login": Login,
    "preview": Preview,
    "hello": Hello,
    "photo_request": PhotoRequest,
    "history_request": HistoryRequest,
    "rename": Rename,
    "pin": Pin,
    "delete": Delete,
    "user_message": UserMessage,
    "cancel": Cancel,
    "retry": Retry,
}


class Refused(Exception):
    """A request that can't be done. The device gets it as an `error` message."""

    def __init__(self, code: str, message: str, **ids: str) -> None:
        super().__init__(message)
        self.message = {"type": "error", "code": code, "message": message, **ids}


def parse(text: str) -> BaseModel:
    """Raises Refused if the message isn't one a device can send."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("type"), str):
        raise Refused("bad_request", "The app sent something that isn't a message.")
    ids = {key: data[key] for key in ("conversation_id", "message_id") if isinstance(data.get(key), str)}
    if data["type"] not in TYPES:
        raise Refused("unsupported", "This server doesn't support that yet.", **ids)
    try:
        return TYPES[data["type"]].model_validate(data)
    except ValidationError as error:
        raise Refused("bad_request", "The app sent a message with something missing or wrong.", **ids) from error
