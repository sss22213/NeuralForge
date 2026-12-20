import os, hashlib, secrets
from pathlib import Path
from contextlib import contextmanager
from dotenv import load_dotenv
from fastapi import HTTPException, Request, Depends
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb as J
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("HUB_DATA", ROOT / "var")).resolve()
DATA.mkdir(exist_ok=True, parents=True, mode=0o700)
for sub in ("objects", "cache", "pending", "datasets", "locks"):
    (DATA / sub).mkdir(exist_ok=True, mode=0o700)
DSN = os.getenv("DATABASE_URL")
if not DSN:
    import fcntl
    import pgserver

    # A PostgreSQL data folder must not be started in two PID namespaces.
    # Sharing is safe for commands run via docker compose exec in the same one.
    namespace = os.readlink("/proc/self/ns/pid")
    pg_guard = (DATA / "locks/pg-namespace").open("a+")
    with (DATA / "locks/pg-start").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            fcntl.flock(pg_guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pg_guard.seek(0)
            if pg_guard.read() != namespace:
                raise RuntimeError(
                    "此資料庫已在其他容器或主機程序執行，請使用 docker compose exec"
                )
        else:
            pg_guard.truncate(0)
            pg_guard.write(namespace)
            pg_guard.flush()
        fcntl.flock(pg_guard, fcntl.LOCK_SH)

    pg = pgserver.get_server(DATA / "pg")
    DSN = pg.get_uri()
pool = ConnectionPool(
    DSN, min_size=1, max_size=16, kwargs={"row_factory": dict_row}, open=True
)
db = pool.connection


def uid():
    return secrets.token_hex(16)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fail(msg="找不到資源", status=404):
    raise HTTPException(status, msg)


def one(c, sql, *args):
    return c.execute(sql, args).fetchone()


def allrows(c, sql, *args):
    return c.execute(sql, args).fetchall()


def need(r):
    if not r:
        fail()
    return r


def init():
    with db() as c:
        c.execute((ROOT / "hub/schema.sql").read_text())


def viewer(request: Request):
    token = request.cookies.get("hub")
    if not token:
        return None
    with db() as c:
        r = one(
            c,
            "select who from sessions where token=%s and expires>now()",
            digest(token),
        )
        return r and r["who"]


def member(u=Depends(viewer)):
    if not u:
        fail("請先登入", 401)
    return u


def version(c, v, user, owner=False):
    x = need(
        one(
            c,
            "select v.*,r.owner,r.name,r.place from versions v join repos r on v.repo=r.id where v.id=%s",
            v,
        )
    )
    if x["owner"] != user and (owner or not x["published"]):
        fail()
    return x


def mine(c, repo, u, lock=False):
    return need(
        one(
            c,
            "select * from repos where id=%s and owner=%s"
            + (" for update" if lock else ""),
            repo,
            u,
        )
    )


def latest(c, repo, u):
    return need(
        one(
            c,
            """select v.id from versions v join repos r on r.id=v.repo where v.repo=%s and (v.published or r.owner=%s) order by v.created desc limit 1""",
            repo,
            u,
        )
    )["id"]


def public(c, repo):
    if not one(c, "select 1 from versions where repo=%s and published limit 1", repo):
        fail()


@contextmanager
def guard(key, wait=True):
    import fcntl

    with (DATA / "locks" / digest(key)).open("a") as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            fail("作業進行中，請稍後重試", 409)
        yield


def create_job(c, u, kind, params, vid=None, phase="queued", key=None):
    i = uid()
    c.execute(
        "insert into jobs(id,owner,kind,params,vid,phase,dedupe) values (%s,%s,%s,%s,%s,%s,%s) on conflict(dedupe) do nothing",
        (i, u, kind, J(params), vid, phase, key),
    )
    return one(c, "select id from jobs where dedupe=%s", key)["id"] if key else i
