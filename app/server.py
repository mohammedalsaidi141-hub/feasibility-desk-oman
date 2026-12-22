# -*- coding: utf-8 -*-
"""Feasibility Desk - web server.

    python app/server.py                 # http://127.0.0.1:8000
    PORT=8080 python app/server.py       # custom port (hosts set PORT)

Env:
    ANSUH_LLM=off        force the AI layer off (template report + rule-based what-if parser)
    ANSUH_LLM=on         allow the direct OpenAI client on a host (needs OPENAI_API_KEY secret)
    LLM_CALLS_PER_HOUR   per-client cap on AI calls (default 30)
    LLM_CALLS_PER_DAY    global daily cap on AI calls (default 400) - a spend backstop
    ASSISTANT_MODEL      chat model for the Desk assistant (default gpt-4o-mini)
    ASSISTANT_USD_PER_DAY  daily USD backstop for the assistant (default 0.50)
    ASSISTANT_TIMEOUT_S  hard limit on one AI answer before the built-in rules answer instead (default 20)
    FEAS_WARM=0          skip the start-up precompute of the demo path (default on)
    FEAS_DISK_CACHE=0    keep engine results in memory only (default: also data/cache/, survives restarts)
"""
import os
import sys
import threading
import time
from collections import defaultdict, deque

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

import adapter  # noqa: E402
import ai  # noqa: E402
import assistant  # noqa: E402

app = FastAPI(title="Feasibility Desk", docs_url=None, redoc_url=None)
STATIC = os.path.join(APP_DIR, "static")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

PER_HOUR = int(os.environ.get("LLM_CALLS_PER_HOUR", "30"))
PER_DAY = int(os.environ.get("LLM_CALLS_PER_DAY", "400"))
_hits = defaultdict(deque)
_day = {"date": None, "n": 0}
_rl = threading.Lock()


def _llm_budget(request: Request):
    """Raise 429 when a client or the whole deployment has used its AI allowance."""
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else "?"))
    now = time.time()
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    with _rl:
        if _day["date"] != today:
            _day.update(date=today, n=0)
        q = _hits[ip]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= PER_HOUR or _day["n"] >= PER_DAY:
            raise HTTPException(429, "AI call limit reached - the engine and charts still work; try the AI again later.")
        q.append(now)
        _day["n"] += 1


def _run_sync(fn, *args):
    try:
        return fn(*args)
    except adapter.ConfigError as e:
        raise HTTPException(400, str(e))


async def _run(fn, *args):
    """v0.9: engine work runs in the thread pool, never on the event loop, so one slow request (a cold site
    comparison) cannot freeze the page or the assistant."""
    return await run_in_threadpool(_run_sync, fn, *args)


WARM = {"state": "off", "times": {}}


@app.on_event("startup")
def _warm_up():
    if os.environ.get("FEAS_WARM", "1") == "0":
        return
    WARM["state"] = "running"

    def job():
        try:
            WARM["times"] = adapter.warm()
            WARM["state"] = "done"
        except Exception as e:  # pragma: no cover
            WARM["state"] = "failed: %s" % type(e).__name__
    threading.Thread(target=job, name="warm-up", daemon=True).start()


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))


@app.get("/api/meta")
def meta():
    m = adapter.meta()
    m["llm"] = ai.llm_mode()
    return m


@app.post("/api/evaluate")
async def evaluate(request: Request):
    cfg = await request.json()
    return await _run(adapter.evaluate, cfg)


@app.post("/api/compare")
async def compare(request: Request):
    cfg = await request.json()
    return await _run(adapter.compare_sites, cfg)


@app.post("/api/scenarios")
async def scenarios(request: Request):
    cfg = await request.json()
    return await _run(adapter.scenarios, cfg)


@app.post("/api/design-checks")
async def design_checks(request: Request):
    body = await request.json()
    return await _run(adapter.design_checks, body)


@app.post("/api/site-matrix")
async def site_matrix(request: Request):
    body = await request.json()
    return await _run(adapter.site_matrix, body)


@app.post("/api/sim-import")
async def sim_import(request: Request):
    body = await request.json()
    return await _run(adapter.sim_import, body)


@app.get("/api/sim-template.csv")
def sim_template():
    return PlainTextResponse(adapter.sim_template(), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="simulation-values-template.csv"'})


@app.post("/api/report")
async def report(request: Request):
    cfg = await request.json()
    if ai.llm_mode() != "off":
        _llm_budget(request)
    return await _run(ai.report, cfg)


@app.post("/api/report.pdf")
async def report_pdf(request: Request):
    """v0.9: downloadable preliminary feasibility report (PDF), deterministic (no AI call), from the cached engine runs."""
    cfg = await request.json()
    import report_pdf as RP
    pdf, fn = await _run(RP.build, cfg)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{fn}"', "Cache-Control": "no-store"})


@app.post("/api/chat")
async def chat(request: Request):
    body = await request.json()
    msgs = body.get("messages") or []
    if not isinstance(msgs, list):
        raise HTTPException(400, "messages must be a list")
    if ai.llm_mode() != "off":
        _llm_budget(request)
    return await _run(ai.chat, body.get("config") or {}, msgs)


@app.get("/api/assistant/meta")
def assistant_meta():
    """What the chat panel needs to draw itself. No secrets: mode and model name only."""
    on = ai.llm_mode() != "off"
    return {"mode": "llm" if on else "rules", "model": assistant.MODEL if on else None,
            "starters": assistant.STARTERS, "per_hour": PER_HOUR}


@app.post("/api/assistant")
async def assistant_chat(request: Request):
    """Project-grounded chat. Streams NDJSON events (meta, delta, scenario, done). Prompts are never logged."""
    body = await request.json()
    msgs = body.get("messages") or []
    if not isinstance(msgs, list) or len(msgs) > 40:
        raise HTTPException(400, "messages must be a list of at most 40 items")
    hist, res = await _run(assistant.prepare, body.get("config") or {}, msgs)
    if ai.llm_mode() != "off":
        _llm_budget(request)
    return StreamingResponse(assistant.stream(body.get("config") or {}, msgs, hist, res),
                             media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/healthz")
def health():
    return JSONResponse({"ok": True, "llm": ai.llm_mode(), "warm_up": WARM["state"], "warm_times_s": WARM["times"],
                         "cache": dict(adapter.CACHE_STATS)})


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Feasibility Desk -> http://{host}:{port}   (AI layer: {ai.llm_mode()})")
    uvicorn.run(app, host=host, port=port, log_level="warning")
