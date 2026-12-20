import os, secrets, threading, time
from typing import Literal
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from argon2 import PasswordHasher
from fastapi import FastAPI, Request, Depends
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from psycopg.errors import UniqueViolation
from .core import ROOT, init, db, allrows, one, fail, digest, viewer
from . import (
    models,
    community,
    storage,
    jobs,
    management,
    sources,
    services,
    catalog,
    relocation,
    ollama,
)


@asynccontextmanager
async def life(app):
    init()
    management.provision()
    stop = threading.Event()
    threads = jobs.run(stop) if os.getenv("HUB_WORKER", "1") == "1" else []
    if threads:
        threads.extend(catalog.run(stop))
        threads.append(ollama.run(stop))
    app.state.probes = services.monitors()
    if os.getenv("HUB_MONITOR", "1") == "1":
        for probe in app.state.probes:
            threading.Thread(target=probe.run, args=(stop,), daemon=True).start()
    yield
    stop.set()
    catalog.wake.set()
    for probe in app.state.probes:
        probe.wake.set()
    for t in threads:
        t.join(2)


app = FastAPI(title="NeuralForge", lifespan=life)
lim = defaultdict(deque)


@app.middleware("http")
async def headers(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "來源不符"}, 403)
        if request.headers.get("x-hub") != "1":
            return JSONResponse({"detail": "缺少 X-Hub 請求標頭"}, 403)
        if request.url.path.startswith("/api/auth/"):
            q = lim[request.client.host]
            now = time.time()
            while q and q[0] < now - 60:
                q.popleft()
            if len(q) >= 20:
                return JSONResponse({"detail": "請稍後再試"}, 429)
            q.append(now)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'"
    )
    if request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-store"
    if (
        not request.cookies.get("visitor")
        and request.method == "GET"
        and "/download/" not in request.url.path
    ):
        r.set_cookie(
            "visitor",
            secrets.token_hex(16),
            httponly=True,
            samesite="lax",
            max_age=86400,
        )
    return r


@app.exception_handler(storage.Invalid)
async def invalid(_, e):
    return JSONResponse({"detail": str(e)}, 422)


@app.exception_handler(OSError)
async def offline(_, e):
    return JSONResponse({"detail": "儲存位置無法使用，請確認連線與容量"}, 503)


@app.exception_handler(UniqueViolation)
async def duplicate(_, e):
    return JSONResponse({"detail": "名稱已使用"}, 409)


ph = PasswordHasher()


class Login(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,31}$")
    password: str = Field(min_length=8, max_length=256)
    invite: str = ""


@app.post("/api/auth/{action}")
def auth(action: str, x: Login):
    with db() as c:
        if action == "register":
            if x.name in management.RESERVED or x.name == management.ADMIN:
                fail("保留名稱", 409)
            if os.getenv("HUB_INVITE") and not secrets.compare_digest(
                x.invite.encode(), os.environ["HUB_INVITE"].encode()
            ):
                fail("邀請碼不正確", 403)
            c.execute(
                "insert into accounts(name,password) values(%s,%s)",
                (x.name, ph.hash(x.password)),
            )
        elif action == "login":
            user = one(c, "select password from accounts where name=%s", x.name)
            if not user or not management.verify(x.name, user["password"], x.password):
                fail("帳號或密碼不正確", 401)
        else:
            fail()
        t = secrets.token_urlsafe(40)
        c.execute(
            "insert into sessions values(%s,%s,now()+interval '14 days')",
            (digest(t), x.name),
        )
        r = JSONResponse({"name": x.name})
        r.set_cookie(
            "hub",
            t,
            httponly=True,
            samesite="lax",
            secure=os.getenv("HTTPS_ONLY") == "1",
            max_age=1209600,
        )
        return r


@app.post("/api/logout")
def logout(request: Request):
    with db() as c:
        c.execute(
            "delete from sessions where token=%s",
            (digest(request.cookies.get("hub", "")),),
        )
    r = JSONResponse(True)
    r.delete_cookie("hub")
    return r


@app.get("/api/me")
def me(u=Depends(viewer)):
    with db() as c:
        preferences = one(c, "select locale,theme from preferences where who=%s", u)
        following = [
            r["target"]
            for r in allrows(
                c, "select target from marks where who=%s and kind='follow'", u
            )
        ]
        unread = one(
            c,
            "select count(*) n from notices n join versions v on v.id=n.vid where who=%s and published and not seen",
            u,
        )["n"]
    return {
        "name": u,
        "admin": management.enabled(u),
        "preferences": preferences,
        "following": following,
        "unread": unread,
        "invite": bool(os.getenv("HUB_INVITE")),
        "gpu": jobs.ENABLED,
        "judge": bool(jobs.JUDGE),
    }


class Preferences(BaseModel):
    locale: Literal["zh-TW", "zh-CN", "en", "ja"]
    theme: Literal["light", "dark"]


@app.put("/api/preferences")
def preferences(x: Preferences, u=Depends(models.member)):
    with db() as c:
        c.execute(
            """insert into preferences(who,locale,theme) values(%s,%s,%s)
            on conflict(who) do update set locale=excluded.locale,theme=excluded.theme""",
            (u, x.locale, x.theme),
        )
    return x


@app.get("/api/services")
async def services_status(refresh: bool = False):
    return [probe.snapshot(refresh) for probe in app.state.probes]


@app.get("/api/storage")
def disk(u=Depends(models.member)):
    return storage.status()


for mod in (community, models, jobs, management, sources, catalog, relocation, ollama):
    app.include_router(mod.router)
static = ROOT / "ui/dist"
app.mount("/assets", StaticFiles(directory=static / "assets", check_dir=False))


@app.get("/")
def index():
    return FileResponse(static / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
def health():
    """Check that the UI is present and PostgreSQL accepts queries."""
    if not (static / "index.html").is_file():
        fail("前端尚未建置", 503)
    with db(timeout=3) as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}
