"""Small chat UI in front of Ollama, with per-request token statistics."""
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
DB_PATH = os.getenv("DB_PATH", "stats.db")
NUM_CTX = int(os.getenv("NUM_CTX", "8192"))
STATIC = Path(__file__).parent / "static"
SKILLS = Path(__file__).parent / "skills"

DETECT_PROMPT = (
    "Detect everything visible in this image, in the foreground and the background, "
    "including large scenery such as mountains, sky, water, roads and vegetation. "
    "Reply with only a JSON array. "
    'Each item: {"label": "<name>", "bbox_2d": [x1, y1, x2, y2]} '
    "with coordinates on a 0-1000 scale."
)

COMPACT_PROMPT = (
    "Summarize our conversation so far in a few short bullet points. "
    "Keep facts, decisions, names and code that later questions may need."
)

COLUMNS = ("time", "model", "mode", "prompt_tokens", "output_tokens",
           "tokens_per_s", "first_token_s", "total_s", "load_s")

app = FastAPI()


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(f"CREATE TABLE IF NOT EXISTS requests ({', '.join(COLUMNS)})")
    return conn


def save(row):
    with closing(db()) as conn, conn:
        conn.execute(f"INSERT INTO requests VALUES ({', '.join('?' * len(COLUMNS))})",
                     [row[c] for c in COLUMNS])


def make_stats(final, model, mode, first_token_s):
    """Turn Ollama's final chunk (durations in nanoseconds) into our row."""
    output = final.get("eval_count", 0)
    eval_s = final.get("eval_duration", 0) / 1e9
    return {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": model,
        "mode": mode,
        "prompt_tokens": final.get("prompt_eval_count", 0),
        "output_tokens": output,
        "tokens_per_s": round(output / eval_s, 1) if eval_s else 0,
        "first_token_s": round(first_token_s, 2),
        "total_s": round(final.get("total_duration", 0) / 1e9, 2),
        "load_s": round(final.get("load_duration", 0) / 1e9, 2),
    }


def parse_boxes(text):
    """Models often wrap JSON in prose or code fences, and may return bad items."""
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if not match:
        return []
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    boxes = []
    for item in items:
        if not isinstance(item, dict):
            continue
        coords = item.get("bbox_2d")
        if not (isinstance(coords, list) and len(coords) == 4
                and all(isinstance(c, (int, float)) for c in coords)):
            continue
        x1, y1, x2, y2 = (min(max(c, 0), 1000) for c in coords)
        if x2 > x1 and y2 > y1:
            boxes.append({"label": str(item.get("label", "?")), "box": [x1, y1, x2, y2]})
    return boxes


class ChatRequest(BaseModel):
    model: str
    messages: list[dict]
    think: bool = False
    mode: str = "chat"  # "chat", "detect" or "compact"
    skill: str | None = None
    system: str = ""  # free text from the "System prompt" box


def load_skills():
    """name -> instructions. Read on each call, so edits need no code change."""
    return {p.stem: p.read_text().strip() for p in sorted(SKILLS.glob("*.md"))}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/models")
async def models():
    try:
        async with httpx.AsyncClient(base_url=OLLAMA_URL, timeout=10) as client:
            response = await client.get("/api/tags")
            response.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(502, f"Ollama is not reachable: {error}")
    return [m["name"] for m in response.json().get("models", [])]


@app.get("/api/skills")
def skills():
    return load_skills()


@app.get("/api/stats")
def stats():
    with closing(db()) as conn:
        rows = conn.execute("SELECT * FROM requests ORDER BY rowid DESC LIMIT 50")
        return [dict(r) for r in rows]


@app.post("/api/chat")
async def chat(request: ChatRequest):
    messages = request.messages
    think = request.think
    if request.mode == "detect":
        images = messages[-1].get("images") if messages else None
        if not images:
            raise HTTPException(400, "Detection needs an image")
        prompt = DETECT_PROMPT
        extra = messages[-1].get("content", "").strip()
        if extra:
            prompt += f"\nAdditional instructions from the user: {extra}"
        messages = [{"role": "user", "content": prompt, "images": images}]
        think = False
    elif request.mode == "compact":
        messages = messages + [{"role": "user", "content": COMPACT_PROMPT}]
        think = False
    else:
        parts = []
        if request.skill:
            # Looked up by name in a fixed list, so a request cannot read other files.
            instructions = load_skills().get(request.skill)
            if instructions is None:
                raise HTTPException(400, f"Unknown skill: {request.skill}")
            parts.append(instructions)
        if request.system.strip():
            parts.append(request.system.strip())
        if parts:
            # One merged message: the model expects a single system message, first.
            messages = [{"role": "system", "content": "\n\n".join(parts)}, *messages]
    payload = {"model": request.model, "messages": messages, "think": think,
               "stream": True, "options": {"num_ctx": NUM_CTX}}

    async def events():
        """One JSON object per line: token..., then done (or error)."""
        start = time.monotonic()
        first_token_s = None
        answer = []
        try:
            # No read timeout: a CPU can take minutes before the first token.
            timeout = httpx.Timeout(None, connect=10)
            async with httpx.AsyncClient(base_url=OLLAMA_URL, timeout=timeout) as client:
                async with client.stream("POST", "/api/chat", json=payload) as response:
                    if response.status_code != 200:
                        detail = (await response.aread()).decode(errors="replace")
                        yield json.dumps({"type": "error", "error": detail}) + "\n"
                        return
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        if "error" in chunk:
                            yield json.dumps({"type": "error", "error": chunk["error"]}) + "\n"
                            return
                        message = chunk.get("message", {})
                        content = message.get("content", "")
                        thinking = message.get("thinking", "")
                        if content or thinking:
                            if first_token_s is None:
                                first_token_s = time.monotonic() - start
                            answer.append(content)
                            yield json.dumps({"type": "token", "content": content,
                                              "thinking": thinking}) + "\n"
                        if chunk.get("done"):
                            row = make_stats(chunk, request.model, request.mode, first_token_s or 0)
                            save(row)
                            done = {"type": "done", "stats": row}
                            if request.mode == "detect":
                                done["boxes"] = parse_boxes("".join(answer))
                            yield json.dumps(done) + "\n"
        except httpx.HTTPError as error:
            yield json.dumps({"type": "error", "error": f"Ollama request failed: {error}"}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")
