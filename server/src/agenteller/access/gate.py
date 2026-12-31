"""Keeps strangers from using up the server, before anything else looks at their connections.

Every connection counts as waiting until its device has logged in. Waiting connections are few and don't last long, so
however many there are, devices that are logged in and the console keep working.
"""

import asyncio
import ipaddress
import socket
import ssl
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

LOGIN_TIME = 10  # seconds, as in docs/protocol.md

type Client = tuple[str, int]
"""The IP address and port a connection comes from. No two open connections have the same."""


def group(address: str) -> str:
    """Who an IP address belongs to. One home or server usually has a whole /64 of IPv6 addresses."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    if ip.version == 4:
        return address
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network((ip, 64), strict=False))


@dataclass(eq=False)
class Visitor:
    socket: socket.socket
    group: str
    opening: asyncio.Task | None = None
    timer: asyncio.TimerHandle | None = None

    @property
    def is_gone(self) -> bool:
        return self.socket.fileno() == -1

    def throw_out(self) -> None:
        if not self.opening or self.is_gone:
            return
        if not self.opening.done():
            self.opening.cancel()  # still agreeing on the encryption
        elif not self.opening.cancelled() and not self.opening.exception():
            self.opening.result()[0].abort()


class Gate:
    MOST_WAITING = 100
    MOST_WAITING_EACH = 10  # from one address
    MOST_NEW_EACH = 60  # from one address in each PERIOD, because every new connection takes work
    PERIOD = 60  # seconds

    def __init__(self) -> None:
        self._waiting: dict[Client, Visitor] = {}
        self._new: Counter[str] = Counter()
        self._period = 0
        self._accepting: asyncio.Task | None = None

    def open(self, listener: socket.socket, encryption: ssl.SSLContext, protocol: Callable[[], asyncio.Protocol]) -> None:
        """Starts letting visitors in. `listener` has to be listening already."""
        self._accepting = asyncio.create_task(self._accept(listener, encryption, protocol))

    def close(self) -> None:
        if self._accepting:
            self._accepting.cancel()
        for client in list(self._waiting):
            self._forget(client).throw_out()

    def logged_in(self, client: Client | None) -> None:
        """The connection may stay from now on, and makes room for another one."""
        if client and tuple(client) in self._waiting:
            self._forget(tuple(client))

    async def _accept(self, listener, encryption, protocol) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                connection, address = await loop.sock_accept(listener)
            except OSError:  # the visitor is already gone, or the computer has run out of something
                await asyncio.sleep(0.1)
                continue
            client = (address[0], address[1])
            if not self._has_room(client):
                connection.close()
                continue
            visitor = self._waiting[client] = Visitor(connection, group(client[0]))
            visitor.opening = loop.create_task(
                loop.connect_accepted_socket(protocol, connection, ssl=encryption, ssl_handshake_timeout=LOGIN_TIME)
            )
            visitor.opening.add_done_callback(_ignore_problems)
            visitor.timer = loop.call_later(LOGIN_TIME, self._too_late, client, visitor)

    def _has_room(self, client: Client) -> bool:
        for other, visitor in list(self._waiting.items()):
            if visitor.is_gone:
                self._forget(other)
        period = int(asyncio.get_running_loop().time() // self.PERIOD)
        if period != self._period:
            self._period = period
            self._new.clear()
        who = group(client[0])
        self._new[who] += 1
        return (
            self._new[who] <= self.MOST_NEW_EACH
            and len(self._waiting) < self.MOST_WAITING
            and sum(visitor.group == who for visitor in self._waiting.values()) < self.MOST_WAITING_EACH
        )

    def _too_late(self, client: Client, visitor: Visitor) -> None:
        if self._waiting.get(client) is visitor:
            del self._waiting[client]
            visitor.throw_out()

    def _forget(self, client: Client) -> Visitor:
        visitor = self._waiting.pop(client)
        if visitor.timer:
            visitor.timer.cancel()
        return visitor


def _ignore_problems(opening: asyncio.Task) -> None:
    """Strangers can fail to connect in many ways, and none of them belongs in the logs."""
    if not opening.cancelled():
        opening.exception()
