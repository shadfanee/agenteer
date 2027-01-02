"""The `agenteller` command."""

import argparse
import asyncio
import errno
import socket
import ssl
import sys

import uvicorn

from agenteller import settings
from agenteller.access import admin
from agenteller.access.gate import Gate
from agenteller.database import Database
from agenteller.server import HOST, WEB_FOLDER, Host, create_app, create_device_app

LARGEST_MESSAGE = 1_000_000  # bytes, as in docs/protocol.md


class DeviceServer(uvicorn.Server):
    """Lets `gate` accept the connections, which uvicorn would do without any limits."""

    def __init__(self, config: uvicorn.Config, gate: Gate, listener: socket.socket) -> None:
        super().__init__(config)
        self._gate, self._listener = gate, listener

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=[])
        self._gate.open(self._listener, self.config.ssl, self._protocol)

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self._gate.close()
        self._listener.close()
        await super().shutdown()

    def _protocol(self) -> asyncio.Protocol:
        return self.config.http_protocol_class(
            config=self.config, server_state=self.server_state, app_state=self.lifespan.state
        )


def main() -> None:
    parser = argparse.ArgumentParser(prog="agenteller", description="Runs the Agenteller server.")
    parser.add_argument("command", nargs="?", choices=["run", "setup", "reset-login"], default="run",
                        help="setup asks for the ports again, reset-login is for a forgotten console password")  # fmt: skip
    parser.add_argument("--port", type=port_argument, help="use this port for the web console once, without saving it")
    parser.add_argument("--device-port", type=port_argument, help="use this port for devices once, without saving it")
    parser.add_argument("--address", help="how devices reach this server, such as home.example.net:8443")
    parser.add_argument("--host", default=HOST, help="address the console listens on; only a container should change it")
    arguments = parser.parse_args()
    try:
        if arguments.command == "setup":
            set_up()
        elif arguments.command == "reset-login":
            reset_login()
        else:
            run(arguments)
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped.")


def port_argument(text: str) -> int:
    try:
        return settings.parse_port(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def run(arguments: argparse.Namespace) -> None:
    port, device_port = arguments.port, arguments.device_port
    if port is None or device_port is None:
        try:
            chosen = settings.load() or (set_up() if port is None else settings.Settings())
        except (ValueError, KeyError, TypeError):
            sys.exit(f"{settings.settings_file()} can't be read. Run `agenteller setup` to choose the ports again.")
        port, device_port = port or chosen.port, device_port or chosen.device_port
    if not (WEB_FOLDER / "index.html").is_file():
        sys.exit("The web console hasn't been built. Run `npm install && npm run build` in the web folder.")
    if port == device_port:
        sys.exit("The web console and the devices need different ports.")
    for number, host in ((port, arguments.host), (device_port, "0.0.0.0")):
        if not is_free(number, host):
            sys.exit(f"Port {number} is already in use. Run `agenteller setup` to choose another.")
    asyncio.run(serve(port, device_port, arguments.host, arguments.address or f"localhost:{device_port}"))


async def serve(port: int, device_port: int, host: str, address: str) -> None:
    shared = Host(settings.folder(), port, address, device_port)
    # Only errors are printed: strangers can cause any number of warnings. Nobody can choose the address in the logs either.
    common = {"log_level": "error", "proxy_headers": False, "server_header": False}
    console = uvicorn.Server(uvicorn.Config(create_app(shared), host=host, port=port, **common))
    listener = socket.create_server(("0.0.0.0", device_port), backlog=128)
    listener.setblocking(False)
    devices = DeviceServer(
        uvicorn.Config(
            create_device_app(shared),
            host="0.0.0.0",
            port=device_port,
            ssl_certfile=shared.certificate.file,
            ws_max_size=LARGEST_MESSAGE,
            ws_ping_interval=20,
            ws_ping_timeout=10,
            ws_per_message_deflate=False,  # so that a small message can't unpack into a large one
            timeout_graceful_shutdown=3,
            **common,
        ),
        shared.gate,
        listener,
    )
    devices.config.load()
    devices.config.ssl.minimum_version = ssl.TLSVersion.TLSv1_3
    shared.start()
    print(f"Agenteller is at http://localhost:{port}\nDevices connect to {shared.address}", flush=True)
    if not admin.exists(shared.database):
        show_setup_code(admin.new_setup_code(shared.database))
    # When one stops, such as after Ctrl-C, the other stops too.
    running = [asyncio.create_task(server.serve()) for server in (console, devices)]
    await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
    console.should_exit = devices.should_exit = True
    await shared.stop()
    await asyncio.gather(*running)


def show_setup_code(code: str) -> None:
    # Plain characters, because not every terminal can show others. The console's setup page shows the same box.
    line, space = f"+{'-' * (len(code) + 6)}+", f"|{' ' * (len(code) + 6)}|"
    box = "\n".join([line, space, f"|   {code}   |", space, line])
    print(f"\nTo create the admin account, open the console and enter this setup code:\n\n{box}\n", flush=True)


def reset_login() -> None:
    """Works while the server is running too."""
    file = settings.folder() / "agenteller.db"
    if not file.is_file():
        sys.exit("There is no admin account yet. Start Agenteller to get a setup code.")
    database = Database(file)
    code = admin.reset(database)
    database.log("Console login was reset", None, "security", "Everyone was signed out.")
    show_setup_code(code)


def set_up() -> settings.Settings:
    if not sys.stdin.isatty():
        sys.exit("Run `agenteller setup` in a terminal to choose the ports, or pass --port.")
    port = ask_for_port("Which port should the web console use?", settings.DEFAULT_PORT)
    device_port = ask_for_port("Which port should devices connect to?", settings.DEFAULT_DEVICE_PORT, "0.0.0.0", other=port)
    chosen = settings.Settings(port, device_port)
    settings.save(chosen)
    print(f"Saved in {settings.settings_file()}")
    return chosen


def ask_for_port(question: str, default: int, host: str = HOST, other: int | None = None) -> int:
    while True:
        answer = input(f"{question} [{default}] ").strip()
        try:
            port = settings.parse_port(answer or str(default))
        except ValueError as error:
            print(error)
            continue
        if port != other and is_free(port, host):
            return port
        print(f"Port {port} is already in use.")


def is_free(port: int, host: str = HOST) -> bool:
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # ignore connections that are just closing
        try:
            probe.bind((host, port))
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                return False
            raise
    return True
