"""The `agenteller-connector` command."""

import argparse
import asyncio
import contextlib
import json
import logging
import logging.handlers
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

from websockets.exceptions import WebSocketException

from agenteller_connector import known, service, storage
from agenteller_connector.connection import NotLinked, Removed, Session, WrongServer, from_base64url, new_key, stay_connected


def main() -> None:
    parser = argparse.ArgumentParser(prog="agenteller-connector", description="Opens the agents on this computer for Agenteller.")
    commands = parser.add_subparsers(dest="command", required=True)
    link_parser = commands.add_parser("link", help="link this computer, with a code from Agenteller's web console")
    link_parser.add_argument("code")
    link_parser.add_argument("--no-background", action="store_true", help="only link it, and don't start it")
    commands.add_parser("status", help="show whether it's running, and the agents on this computer")
    add_parser = commands.add_parser("add", help='add an agent of your own, such as: add "Atlas" atlas --acp')
    add_parser.add_argument("name")
    add_parser.add_argument("agent", nargs=argparse.REMAINDER, help="the command that starts it in ACP mode")
    commands.add_parser("remove", help="remove an agent of your own").add_argument("name")
    commands.add_parser("start", help="run in the background, also after a restart")
    commands.add_parser("stop", help="stop, and don't start with the computer anymore")
    run_parser = commands.add_parser("run", help="run in this terminal instead of the background")
    run_parser.add_argument("--in-background", action="store_true", help=argparse.SUPPRESS)
    commands.add_parser("unlink", help="stop, and forget the server")
    commands.add_parser("uninstall", help="unlink, and remove the connector from this computer")
    arguments = parser.parse_args()
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        sys.exit("Run this as yourself, not as root. Agents would be able to change everything on this computer.")
    _set_up_logs(getattr(arguments, "in_background", False))
    logging.getLogger("websockets").setLevel(logging.ERROR)
    try:
        if arguments.command == "link":
            asyncio.run(link(arguments.code))
            if not arguments.no_background:
                start()
        elif arguments.command == "run":
            asyncio.run(run(arguments.in_background))
        elif arguments.command == "status":
            show_status()
        elif arguments.command == "add":
            known.add_own(arguments.name, arguments.agent)
            print(f"{arguments.name} can be added in Agenteller now.")
        elif arguments.command == "remove":
            print("Removed." if known.remove_own(arguments.name) else f"You haven't added {arguments.name}.")
        elif arguments.command == "start":
            if not storage.load():
                raise NotLinked("This computer isn't linked yet. Get a code in Agenteller's web console.")
            start()
        elif arguments.command == "stop":
            print("Stopped." if service.stop() else "It isn't set up to run in the background.")
        elif arguments.command == "uninstall":
            uninstall()
        else:
            service.stop()
            print("Unlinked. Also remove this computer in Agenteller." if storage.forget() else "This computer isn't linked.")
    except Removed as problem:
        print(problem)
        clean_up(getattr(arguments, "in_background", False))
    except (storage.Unusable, NotLinked) as problem:
        if getattr(arguments, "in_background", False):
            print(problem)  # ends well, or the system would start it again and again
        else:
            sys.exit(str(problem))
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


def _set_up_logs(in_background: bool) -> None:
    """In the background only Linux keeps what it prints, so elsewhere it goes into a file."""
    handlers = None
    if in_background and sys.platform != "linux":
        storage.folder().mkdir(parents=True, exist_ok=True)
        file = storage.folder() / "connector.log"
        handlers = [logging.handlers.RotatingFileHandler(file, maxBytes=1_000_000, backupCount=1, encoding="utf-8")]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S", handlers=handlers)


def uninstall() -> None:
    if not _is_own_installation():
        sys.exit("It wasn't installed with Agenteller's line. Use `unlink`, and then remove it the way you installed it.")
    clean_up()
    print("Also remove this computer in Agenteller.")


def _is_own_installation() -> bool:
    return storage.data_folder() in Path(sys.executable).parents


def clean_up(in_background: bool = False) -> None:
    """Removes everything that Agenteller's line put on this computer. Only the user's own list of agents stays.

    `in_background` is whether this is the process that the system keeps running, which can't wait for its own end.
    """
    if not in_background:
        service.stop()
    logging.shutdown()  # Windows can't delete a file that's in use
    storage.forget()
    for name in ("running.lock", "running.pid", "connector.log", "connector.log.1"):
        with contextlib.suppress(OSError):
            (storage.folder() / name).unlink()
    if not _is_own_installation():
        if in_background:
            service.stop(from_inside=True)
        return
    with contextlib.suppress(OSError):
        storage.folder().rmdir()
    folder, command = storage.data_folder(), Path.home() / ".local" / "bin" / "agenteller-connector"
    if command.is_symlink() and folder in Path(os.readlink(command)).parents:
        command.unlink()
    if sys.platform == "win32":  # it can't delete a program that's still running, such as this one
        later = f'for /l %i in (1,1,15) do if exist "{folder}" (ping -n 2 127.0.0.1 >nul & rmdir /s /q "{folder}")'
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(f'cmd /d /s /c "{later}"', creationflags=flags, cwd=Path.home())
    else:
        shutil.rmtree(folder, ignore_errors=True)
    print("The connector was removed from this computer.", flush=True)
    if in_background:
        service.stop(from_inside=True)  # last, because on a Mac this process ends here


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
            print("Linked.")
            return
    sys.exit("This computer couldn't be linked. Check that Agenteller is running and can be reached from here.")


def start() -> None:
    service.start()
    print("The connector runs in the background now, also after a restart.")
    if service.waits_for_login():
        print("It starts when you log in. To start it before that, such as on a server, run: loginctl enable-linger")


async def run(waits: bool) -> None:
    link = storage.load()
    if not link:
        raise NotLinked("This computer isn't linked yet. Get a code in Agenteller's web console.")
    while not (lock := storage.only_one()):
        if not waits:
            sys.exit("The connector is already running on this computer. One is enough for all agents.")
        await asyncio.sleep(2)
    service.process_file().write_text(str(os.getpid()))
    task = asyncio.current_task()
    if sys.platform != "win32":
        for ending in (signal.SIGTERM, signal.SIGHUP):
            asyncio.get_running_loop().add_signal_handler(ending, task.cancel)
    with contextlib.suppress(asyncio.CancelledError):  # a signal
        try:
            await stay_connected(link, lambda address: logging.info("Connected to Agenteller at %s", address))
        finally:
            lock.close()


def show_status() -> None:
    link = storage.load()
    print(f"Linked to {link.addresses[-1]}" if link else "Not linked")
    lock = storage.only_one()
    print("Running in the background" if service.is_running() else "Not running" if lock else "Running in a terminal")
    if lock:
        lock.close()
    found = known.find_all()
    for agent in found:
        print(f"{agent.name}: ready")
    if not found:
        print("No agents were found.")
