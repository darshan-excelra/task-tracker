"""Task helper: Gemini free tier, with rule-based backup."""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WHEN = r"\b(?:(?:by|on|due)\s+)?(today|tomorrow|(?:(?:next|this)\s+)?(?:%s))\b" % "|".join(DAYS)
LEVEL = r"\b(urgent|asap|important|high priority|low priority)\b"

def today_date():
    return datetime.now(IST).date()

def rule_parse(text):
    title, due, priority = text, None, "medium"

    level = re.search(LEVEL, title, re.I)
    if level:
        priority = "low" if level.group(1).lower() == "low priority" else "high"
        title = re.sub(LEVEL, "", title, flags=re.I)

    when = re.search(WHEN, title, re.I)
    if when:
        word = when.group(1).lower().split()[-1]
        today = today_date()
        if word == "today":
            days = 0
        elif word == "tomorrow":
            days = 1
        else:   # the next such weekday after today
            days = (DAYS.index(word) - today.weekday() - 1) % 7 + 1
        due = (today + timedelta(days=days)).isoformat()
        title = title[:when.start()] + title[when.end():]

    title = " ".join(title.split()).strip(" ,.-")
    return {"title": title or text, "due_date": due, "priority": priority}

def rule_answer(question, tasks):
    q = question.lower()
    today = today_date()
    pending = [t for t in tasks if not t["done"]]

    def due(t):
        return date.fromisoformat(t["due_date"]) if t["due_date"] else None

    if re.search(r"\b(done|finished|completed)\b", q):
        label, found = "Completed", [t for t in tasks if t["done"]]
    elif "overdue" in q:
        label, found = "Overdue", [t for t in pending if due(t) and due(t) < today]
    elif "urgent" in q or "high" in q:
        label, found = "Urgent", [t for t in pending if t["priority"] == "high"]
    elif "tomorrow" in q:
        day = today + timedelta(days=1)
        label, found = "Due tomorrow", [t for t in pending if due(t) == day]
    elif "today" in q:
        label, found = "Due today", [t for t in pending if due(t) == today]
    elif "week" in q:
        end = today + timedelta(days=7)
        label, found = "Due in the next 7 days", [
            t for t in pending if due(t) and today <= due(t) <= end]
    elif "pending" in q or "left" in q:
        label, found = "Pending", pending
    else:
        return "Try asking: pending, urgent, today, tomorrow, this week, overdue or done."

    if not found:
        return f"{label}: none."
    lines = [f"- {t['title']}" + (f" (due {t['due_date']})" if t["due_date"] else "")
             for t in found]
    return f"{label}: {len(found)}\n" + "\n".join(lines)

def ask_gemini(system, text):
    """Return Gemini's reply, or None if there is no key or the call fails."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    model = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent")
    body = {"system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}]}
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.load(response)
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip() or None
    except (OSError, ValueError, KeyError, IndexError) as error:
        print("Gemini failed:", error)
        return None

def parse_task(text):
    today = today_date().strftime("%A, %Y-%m-%d")
    reply = ask_gemini(
        f"Today is {today}. Turn the user's text into a task. Reply with only "
        "JSON with these keys: title (string), due_date (YYYY-MM-DD or null), "
        "priority (low, medium or high).", text)
    if reply:
        try:
            data = json.loads(reply[reply.find("{"):reply.rfind("}") + 1])
            due = data.get("due_date")
            if due:
                due = date.fromisoformat(due).isoformat()
            priority = data.get("priority")
            if priority not in ("low", "medium", "high"):
                priority = "medium"
            return {"title": str(data["title"]), "due_date": due,
                    "priority": priority}
        except (ValueError, KeyError, TypeError):
            pass
    return rule_parse(text)

def answer_question(question, tasks):
    today = today_date().strftime("%A, %Y-%m-%d")
    reply = ask_gemini(
        f"Today is {today}. You help the user with their tasks. Answer briefly "
        f"in plain text. The tasks are: {json.dumps(tasks)}", question)
    return reply or rule_answer(question, tasks)