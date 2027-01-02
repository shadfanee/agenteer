"""Decides whether a connection is from a device that may reach an agent."""

import time
from collections import defaultdict

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from agenteller.access import devices, invites, password
from agenteller.access.gate import group
from agenteller.access.password import Context
from agenteller.database import Database
from agenteller.encoding import base64url
from agenteller.messages import Login, PasswordProof, Preview

PURPOSE = b"agent-login-v1"


class NotLetIn(Exception):
    """Says why, for the logs. The device isn't told."""


BAD_INVITE = "Its invite had expired, was already used, or was for another agent."


def log_in(database: Database, agent_id: str, login: Login, context: Context) -> tuple[str, str]:
    """Returns the device's ID, and what added it: "invite", "password", or "" if it was known. Raises NotLetIn."""
    if not is_signed(login, PURPOSE + context.nonce + context.fingerprint):
        raise NotLetIn("Its signature was wrong.")
    if known := devices.find(database, agent_id, login.public_key):
        return known, ""
    if login.invite is not None:
        if not invites.use(database, agent_id, login.invite):
            raise NotLetIn(BAD_INVITE)
        added_with = "invite"
    elif login.password is not None:
        _check_password(database, agent_id, login.password, context)
        added_with = "password"
    else:
        raise NotLetIn("It was never added, or it has been removed.")
    device_id = devices.add(database, agent_id, login.public_key)
    if not device_id:
        raise NotLetIn("Its key is already used for another agent.")
    return device_id, added_with


def preview(database: Database, agent_id: str, request: Preview, context: Context) -> dict[str, str]:
    """What to add to the preview. Raises NotLetIn. Adds no device, and a wrong password counts like in a login."""
    if request.invite is not None:
        if not invites.is_good(database, agent_id, request.invite):
            raise NotLetIn(BAD_INVITE)
        return {}
    if request.password is not None:
        return {"proof": base64url(_check_password(database, agent_id, request.password, context))}
    raise NotLetIn("It had no invite or password.")


def _check_password(database: Database, agent_id: str, attempt: PasswordProof, context: Context) -> bytes:
    if not password.is_allowed(database):
        raise NotLetIn("It used a password, but adding devices with a password is turned off.")
    is_on = database.one("SELECT 1 FROM agents WHERE id = ? AND password_hash IS NOT NULL", agent_id)
    proof = password.check(database, agent_id, attempt, context)
    if not proof:
        raise NotLetIn("The password was wrong." if is_on else "It used a password, but this agent has none.")
    return proof


def is_signed(login: Login, text: bytes) -> bool:
    """Whether whoever sent this has the private key."""
    try:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), login.public_key)
        key.verify(login.signature, text, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return False
    return True


class FailedLogins:
    """Refuses new devices from an address for a while after too many failed logins.

    It also keeps strangers from pushing everything else out of the logs.
    """

    LIMIT = 10
    PERIOD = 10 * 60  # seconds
    LOGGED_PER_HOUR = 20

    def __init__(self) -> None:
        self._times: dict[str, list[float]] = defaultdict(list)
        self._hour = 0
        self._this_hour = 0

    def add(self, address: str) -> bool:
        """Whether the address is refused from now on."""
        self._forget_old()
        times = self._times[group(address)]
        times.append(time.monotonic())
        return len(times) == self.LIMIT

    def may_log(self) -> bool:
        """Whether to log another one. The last one that's allowed should say that more may follow."""
        hour = int(time.monotonic() // 3600)
        if hour != self._hour:
            self._hour, self._this_hour = hour, 0
        self._this_hour += 1
        return self._this_hour <= self.LOGGED_PER_HOUR

    @property
    def is_last_logged(self) -> bool:
        return self._this_hour == self.LOGGED_PER_HOUR

    def is_refused(self, address: str) -> bool:
        self._forget_old()
        return len(self._times.get(group(address), [])) >= self.LIMIT

    def _forget_old(self) -> None:
        oldest = time.monotonic() - self.PERIOD
        for address, times in list(self._times.items()):
            recent = [moment for moment in times if moment > oldest]
            if recent:
                self._times[address] = recent
            else:
                del self._times[address]
