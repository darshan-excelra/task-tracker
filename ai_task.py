import json
import os
from datetime import date, datetime, timedelta, timezone
import anthropic

IST = timezone(timedelta(hours=5, minutes=30))

def plain(text):
    return {"title": text, "due_date": None, "priority": "medium"}

def parse_task(text):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return plain(text)
    today = datetime.now(IST).strftime("%A, %Y-%m-%d")
    system = (f"Today is {today}. Turn the user's text into a task. "
              "Reply with only JSON with these keys: title (string), "
              "due_date (YYYY-MM-DD or null), priority (low, medium or high).")
    try:
        client = anthropic.Anthropic(timeout=15, max_retries=1)
        reply = client.messages.create(
            model="claude-haiku-5-5", max_tokens=1000, system=system,
            messages=[{"role": "user", "content": text}])
        raw = "".join(b.text for b in reply.content if b.type == "text")
        data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        due = data.get("due_date")
        if due:
            due = date.fromisoformat(due).isoformat()
        priority = data.get("priority")
        if priority not in ("low", "medium", "high"):
            priority = "medium"
        return {"title": str(data["title"]), "due_date": due, "priority": priority}
    except (anthropic.AnthropicError, ValueError, KeyError, TypeError):
        return plain(text)   # still save what the user typed

def answer_question(question, tasks):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return "AI is not set up yet."
    today = datetime.now(IST).strftime("%A, %Y-%m-%d")
    try:
        client = anthropic.Anthropic(timeout=15, max_retries=1)
        reply = client.messages.create(
            model="claude-haiku-5-5", max_tokens=1000,
            system=f"Today is {today}. Answer briefly in plain text, "
                   f"using only these tasks: {json.dumps(tasks)}",
            messages=[{"role": "user", "content": question}])
        return "".join(b.text for b in reply.content if b.type == "text")
    except anthropic.AnthropicError:
        return "Couldn't answer right now. Try again."