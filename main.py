import hashlib, secrets
from fastapi import Depends
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import sqlite3
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


app = FastAPI()

class TaskIn(BaseModel):
    title: str
    done: bool = False

def run(sql, values=()):
    db = sqlite3.connect("tasks.db")
    db.row_factory = sqlite3.Row
    with db:
        cursor = db.execute(sql, values)
        rows = [dict(r) for r in cursor.fetchall()]
    db.close()
    return rows, cursor.lastrowid

run("""CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    done INTEGER NOT NULL)""")

run("""CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL)""")

security = HTTPBasic()

class UserIn(BaseModel):
    username: str
    password: str

def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(),
                               salt.encode(), 600_000).hex()

def find_user(username):
    rows, _ = run("SELECT * FROM users WHERE username = ?", (username,))
    return rows[0] if rows else None

@app.post("/register", status_code=201)
def register(user: UserIn):
    if find_user(user.username):
        raise HTTPException(409, "Username already taken")
    rows, _ = run("SELECT COUNT(*) AS count FROM users")
    role = "admin" if rows[0]["count"] == 0 else "user"
    salt = secrets.token_hex(16)
    run("INSERT INTO users VALUES (?, ?, ?, ?)",
        (user.username, salt, hash_password(user.password, salt), role))
    return {"username": user.username, "role": role}

def current_user(login: HTTPBasicCredentials = Depends(security)):
    user = find_user(login.username)
    if not user or not secrets.compare_digest(
            hash_password(login.password, user["salt"]), user["password_hash"]):
        raise HTTPException(401, "Wrong username or password",
                            headers={"WWW-Authenticate": "Basic"})
    return user

def admin_only(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admins only")
    return user

@app.get("/")
def home():
    return {"message": "Task tracker is running"}

@app.get("/about")
def about():
    return {"message": "DARSHAN"}

@app.post("/tasks", status_code=201, dependencies=[Depends(current_user)])
def add_task(task: TaskIn):
    _, new_id = run("INSERT INTO tasks (title, done) VALUES (?, ?)",
                    (task.title, task.done))
    return {"id": new_id, "title": task.title, "done": task.done}

@app.get("/tasks", dependencies=[Depends(current_user)])
def list_tasks():
    rows, _ = run("SELECT * FROM tasks")
    return rows

@app.get("/tasks/count")
def count_tasks():
    rows, _ = run("SELECT COUNT(*) AS count FROM tasks")
    return rows[0]

def check_exists(task_id):
    rows, _ = run("SELECT id FROM tasks WHERE id = ?", (task_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Task not found")

@app.put("/tasks/{task_id}", dependencies=[Depends(current_user)])
def update_task(task_id: int, task: TaskIn):
    check_exists(task_id)
    run("UPDATE tasks SET title = ?, done = ? WHERE id = ?",
        (task.title, task.done, task_id))
    return {"id": task_id, "title": task.title, "done": task.done}

@app.delete("/tasks/{task_id}", dependencies=[Depends(admin_only)])
def delete_task(task_id: int):
    check_exists(task_id)
    run("DELETE FROM tasks WHERE id = ?", (task_id,))
    return {"message": "Task deleted"}

@app.post("/login")
def login(user: UserIn):
    found = find_user(user.username)
    if not found or not secrets.compare_digest(
            hash_password(user.password, found["salt"]), found["password_hash"]):
        raise HTTPException(401, "Wrong username or password")
    return {"message": "Login successful", "role": found["role"]}

@app.get("/app")
def web_page():
    return FileResponse("index.html")