"""The `agenteller-connector` command."""

import argparse
import asyncio
import contextlib
import json
import logging
import os
import signal
import sys

from websockets.exceptions import WebSocketException

from agenteller_connector import known, storage
from agenteller_connector.connection import NotLinked, Session, WrongServer, from_base64url, new_key, stay_connected


def main() -> None:
    parser = argparse.ArgumentParser(prog="agenteller-connector", description="Opens the agents on this computer for Agenteller.")
    commands = parser.add_subparsers(dest="command", required=True)
    link_parser = commands.add_parser("link", help="link this computer, with a code from Agenteller's web console")
    link_parser.add_argument("code")
    commands.add_parser("run", help="stay connected, and open agents when Agenteller asks")
    commands.add_parser("agents", help="show the agents on this computer")
    commands.add_parser("unlink", help="forget the server")
    arguments = parser.parse_args()
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        sys.exit("Run this as yourself, not as root. Agents would be able to change everything on this computer.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("websockets").setLevel(logging.ERROR)
    try:
        if arguments.command == "link":
            asyncio.run(link(arguments.code))
        elif arguments.command == "run":
            asyncio.run(run())
        elif arguments.command == "agents":
            show_agents()
        else:
            print("Unlinked. Also remove this computer in Agenteller." if storage.forget() else "This computer isn't linked.")
    except (storage.Unusable, NotLinked) as problem:
        sys.exit(str(problem))
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


def read_code(code: str) -> tuple[storage.Link, str]:
    try:
        content = json.loads(from_base64url(code.strip()))
        from_base64url(content["fingerprint"])
        if content["version"] != 1 or not all(isinstance(address, str) for address in content["addresses"]):
            raise ValueError
        return storage.Link(content["addresses"], content["fingerprint"], new_key()), content["secret"]
    except (ValueError, KeyError, TypeError):
        sys.exit("That isn't a code from Agenteller. Copy all of it.")


async def link(code: str) -> None:
    new, secret = read_code(code)
    for address in list(new.addresses):
        try:
            await Session(new).run(address, secret, lambda address: None, stays=False)
        except WrongServer:
            print(f"{address} is another server.")
        except (OSError, TimeoutError, WebSocketException):
            print(f"{address} can't be reached.")
        else:
            storage.save(new)
            print("Linked. Start it with: agenteller-connector run")
            return
    sys.exit("This computer couldn't be linked. Check that Agenteller is running and can be reached from here.")


async def run() -> None:
    link = storage.load()
    if not link:
        raise NotLinked("This computer isn't linked yet. Get a code in Agenteller's web console.")
    task = asyncio.current_task()
    for ending in (signal.SIGTERM, signal.SIGHUP):
        asyncio.get_running_loop().add_signal_handler(ending, task.cancel)
    with contextlib.suppress(asyncio.CancelledError):  # a signal
        await stay_connected(link, lambda address: logging.info("Connected to Agenteller at %s", address))


def show_agents() -> None:
    found = known.find_all()
    for agent in found:
        print(f"{agent.name}: {agent.problem or 'ready'}{f' Install it with: {agent.install}' if agent.install else ''}")
    if not found:
        print("No agents were found.")
    print(f"Add your own in {known.own_file()}")
