import importlib
import sys
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # no paid calls
    monkeypatch.syspath_prepend(str(__import__("pathlib").Path(__file__).parent))
    monkeypatch.chdir(tmp_path)      # use an empty temporary database
    sys.modules.pop("main", None)    # load the app fresh
    main = importlib.import_module("main")
    return TestClient(main.app)

def register(client, name):
    client.post("/register", json={"username": name, "password": "pass123"})
    return (name, "pass123")

def test_login_required(client):
    assert client.get("/tasks").status_code == 401

def test_add_and_list(client):
    admin = register(client, "admin1")
    res = client.post("/tasks", json={"title": "Test"}, auth=admin)
    assert res.status_code == 201
    assert client.get("/tasks", auth=admin).json()[0]["title"] == "Test"

def test_users_only_see_own_tasks(client):
    admin = register(client, "admin1")
    user = register(client, "user1")
    client.post("/tasks", json={"title": "Private"}, auth=admin)
    assert client.get("/tasks", auth=user).json() == []
    assert client.put("/tasks/1", json={"title": "Hack"}, auth=user).status_code == 404
    assert client.delete("/tasks/1", auth=user).status_code == 404

def test_delete_own_or_as_admin(client):
    admin = register(client, "admin1")
    user = register(client, "user1")
    client.post("/tasks", json={"title": "One"}, auth=user)
    client.post("/tasks", json={"title": "Two"}, auth=user)
    assert client.delete("/tasks/1", auth=user).status_code == 200
    assert client.delete("/tasks/2", auth=admin).status_code == 200