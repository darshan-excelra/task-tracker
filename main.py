import hashlib, secrets
from fastapi import Depends
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import sqlite3
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from ai_task import parse_task, answer_question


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
    done INTEGER NOT NULL,
    owner TEXT,
    due_date TEXT,
    priority TEXT DEFAULT 'medium')""")

run("""CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL)""")

# Upgrade an older database: add the owner column, give old tasks to an admin
columns, _ = run("PRAGMA table_info(tasks)")
if "owner" not in [c["name"] for c in columns]:
    run("ALTER TABLE tasks ADD COLUMN owner TEXT")
    run("""UPDATE tasks SET owner =
        (SELECT username FROM users WHERE role = 'admin' LIMIT 1)""")

columns, _ = run("PRAGMA table_info(tasks)")
names = [c["name"] for c in columns]
if "due_date" not in names:
    run("ALTER TABLE tasks ADD COLUMN due_date TEXT")
if "priority" not in names:
    run("ALTER TABLE tasks ADD COLUMN priority TEXT DEFAULT 'medium'")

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

@app.get("/")
def home():
    return {"message": "Task tracker is running"}

@app.get("/about")
def about():
    return {"message": "DARSHAN"}

@app.post("/tasks", status_code=201)
def add_task(task: TaskIn, user=Depends(current_user)):
    parsed = parse_task(task.title)
    _, new_id = run(
        "INSERT INTO tasks (title, done, owner, due_date, priority) "
        "VALUES (?, ?, ?, ?, ?)",
        (parsed["title"], task.done, user["username"],
         parsed["due_date"], parsed["priority"]))
    return {"id": new_id, "done": task.done, **parsed}

@app.get("/tasks")
def list_tasks(user=Depends(current_user)):
    rows, _ = run("SELECT id, title, done, due_date, priority FROM tasks WHERE owner = ?",
                  (user["username"],))
    return rows

@app.get("/tasks/count")
def count_tasks(user=Depends(current_user)):
    rows, _ = run("SELECT COUNT(*) AS count FROM tasks WHERE owner = ?",
                  (user["username"],))
    return rows[0]

def check_access(task_id, user, admin_allowed=False):
    rows, _ = run("SELECT owner FROM tasks WHERE id = ?", (task_id,))
    is_admin = admin_allowed and user["role"] == "admin"
    if not rows or (rows[0]["owner"] != user["username"] and not is_admin):
        raise HTTPException(status_code=404, detail="Task not found")

@app.put("/tasks/{task_id}")
def update_task(task_id: int, task: TaskIn, user=Depends(current_user)):
    check_access(task_id, user)
    run("UPDATE tasks SET title = ?, done = ? WHERE id = ?",
        (task.title, task.done, task_id))
    return {"id": task_id, "title": task.title, "done": task.done}

@app.delete("/tasks/{task_id}")
def delete_task(task_id: int, user=Depends(current_user)):
    check_access(task_id, user, admin_allowed=True)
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

class Question(BaseModel):
    text: str

@app.post("/ask")
def ask(q: Question, user=Depends(current_user)):
    tasks, _ = run("SELECT title, done, due_date, priority "
                   "FROM tasks WHERE owner = ?", (user["username"],))
    return {"answer": answer_question(q.text, tasks)}