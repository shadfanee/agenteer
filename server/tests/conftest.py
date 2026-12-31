import pytest
from starlette.testclient import TestClient

from agenteller.agents.pretend import PretendAgent
from agenteller.server import Host, create_app, create_device_app


@pytest.fixture(autouse=True)
def quick(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(PretendAgent, "WAKING", 0)
    monkeypatch.setattr(PretendAgent, "PER_WORD", 0.001)


@pytest.fixture
def host(tmp_path):
    return Host(tmp_path / "data", 9000, "home.example.net:8443")


@pytest.fixture
def client(host, tmp_path):
    """The console. Devices can connect to it too here, so that both share one event loop."""
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("console")
    (web / "200.html").write_text("any page")
    app = create_app(host, web)
    app.router.routes.insert(0, create_device_app(host).routes[0])
    with TestClient(app, base_url="http://localhost:9000") as client:
        yield client
