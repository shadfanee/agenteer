"""Decides whether a connection is from a device that may reach an agent."""

import time
from collections import defaultdict

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from agenteer.access import devices, invites, password
from agenteer.database import Database
from agenteer.messages import Login, Preview

PURPOSE = b"agent-login-v1"


async def log_in(database: Database, agent_id: str, login: Login, nonce: bytes, fingerprint: bytes) -> str | None:
    """Returns the device's ID, or None if it isn't let in. Adds the device if it has a good invite or password."""
    if not _signed(login, PURPOSE + nonce + fingerprint):
        return None
    if known := devices.find(database, agent_id, login.public_key):
        return known
    if login.invite is not None:
        may_join = invites.use(database, agent_id, login.invite)
    elif login.password is not None:
        may_join = await password.is_right(database, agent_id, login.password)
    else:
        may_join = False
    return devices.add(database, agent_id, login.public_key) if may_join else None


async def may_preview(database: Database, agent_id: str, preview: Preview) -> bool:
    """Whether it has a good invite or password. Adds no device, and a wrong password counts like in a login."""
    if preview.invite is not None:
        return invites.is_good(database, agent_id, preview.invite)
    if preview.password is not None:
        return await password.is_right(database, agent_id, preview.password)
    return False


def _signed(login: Login, text: bytes) -> bool:
    try:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), login.public_key)
        key.verify(login.signature, text, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return False
    return True


class FailedLogins:
    """Refuses an address for a while after too many failed logins."""

    LIMIT = 10
    PERIOD = 10 * 60  # seconds

    def __init__(self) -> None:
        self._times: dict[str, list[float]] = defaultdict(list)

    def add(self, address: str) -> None:
        self._forget_old()
        self._times[address].append(time.monotonic())

    def is_refused(self, address: str) -> bool:
        self._forget_old()
        return len(self._times.get(address, [])) >= self.LIMIT

    def _forget_old(self) -> None:
        oldest = time.monotonic() - self.PERIOD
        for address, times in list(self._times.items()):
            recent = [moment for moment in times if moment > oldest]
            if recent:
                self._times[address] = recent
            else:
                del self._times[address]
