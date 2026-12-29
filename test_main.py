import importlib
import sys
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def client(tmp_path, monkeypatch):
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

def test_only_admin_can_delete(client):
    admin = register(client, "admin1")
    user = register(client, "user1")
    client.post("/tasks", json={"title": "Test"}, auth=admin)
    assert client.delete("/tasks/1", auth=user).status_code == 403
    assert client.delete("/tasks/1", auth=admin).status_code == 200