"""Only the account provisioned by the operator may configure model locations."""

import os
import re
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, ConfigDict

from . import storage as fs
from .core import DATA, db, one, allrows, uid, fail, need, member

ADMIN = os.getenv("ADMIN_USERNAME", "admin").strip()
PASSWORD = os.environ.pop("ADMIN_PASSWORD", "")
HF_TOKEN = os.environ.pop("HF_TOKEN", "")
RESERVED = {"neuralforge", "modelbay"}
PREFIX = "!compose!"
ph = PasswordHasher()
router = APIRouter(prefix="/api/admin")


def enabled(u):
    return bool(PASSWORD and u and u == ADMIN)


def administrator(u=Depends(member)):
    if not enabled(u):
        fail("僅限管理員使用", 403)
    return u


def verify(name, encoded, plain):
    if encoded.startswith(PREFIX):
        if not enabled(name):
            return False
        encoded = encoded[len(PREFIX) :]
    elif enabled(name):
        return False
    try:
        return bool(encoded and ph.verify(encoded, plain))
    except VerificationError:
        return False


def provision():
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{1,31}", ADMIN) or ADMIN in RESERVED:
        raise RuntimeError("ADMIN_USERNAME 必須是 2–32 個小寫英文、數字、底線或連字號")
    if PASSWORD and not 8 <= len(PASSWORD) <= 256:
        raise RuntimeError("ADMIN_PASSWORD 長度須為 8–256")
    with db() as c:
        # Retired identities stay reserved and keep their private repositories.
        c.execute(
            "delete from sessions where who in (select name from accounts where left(password,%s)=%s and name<>%s)",
            (len(PREFIX), PREFIX, ADMIN if PASSWORD else ""),
        )
        if PASSWORD:
            row = one(
                c, "select password from accounts where name=%s for update", ADMIN
            )
            if row and not row["password"].startswith(PREFIX):
                raise RuntimeError(
                    "ADMIN_USERNAME 與一般帳號衝突，請指定其他名稱。未變更原帳號。"
                )
            if not row or not verify(ADMIN, row["password"], PASSWORD):
                secret = PREFIX + ph.hash(PASSWORD)
                if row:
                    c.execute(
                        "update accounts set password=%s where name=%s", (secret, ADMIN)
                    )
                else:
                    c.execute(
                        "insert into accounts(name,password) values(%s,%s)",
                        (ADMIN, secret),
                    )
                c.execute("delete from sessions where who=%s", (ADMIN,))
        if one(
            c,
            "insert into site_options values('upload','local') on conflict do nothing returning key",
        ):
            for kind, label in [
                ("local", "本機模型目錄"),
                ("heretic", "Heretic 訓練成果"),
                ("forge", "LoRA Forge 訓練成果"),
            ]:
                c.execute(
                    "insert into locations(id,kind,label,path) values (%s,%s,%s,'') on conflict do nothing",
                    (uid(), kind, label),
                )
    for key in ("sources", "uploads"):
        (DATA / key).mkdir(exist_ok=True, mode=0o700)


class Location(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    kind: Literal[
        "local", "nas", "heretic", "forge", "hf", "upload_local", "upload_nas"
    ]
    label: str = Field(min_length=1, max_length=72)
    path: str = Field(default="", max_length=320)
    revision: str = Field(default="", max_length=128)


def clean(x):
    if x.kind == "hf":
        x.path = x.path.removeprefix("https://huggingface.co/").rstrip("/")
        x.revision = x.revision or "main"
        if (
            len(x.path.split("/")) > 2
            or not all(
                re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}", v)
                for v in x.path.split("/")
            )
            or ".." in x.path
        ):
            fail("請填入 Hugging Face 模型 ID，例如作者/模型名稱", 422)
        if (
            not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", x.revision)
            or ".." in x.revision
        ):
            fail("分支或版本格式錯誤", 422)
    else:
        x.revision = ""
        fs.check_directory(x.path)
        if x.kind in ("heretic", "forge") and any(
            s.startswith("mh-") for s in x.path.split("/")
        ):
            fail("平台工作暫存目錄不可作為來源", 422)
        if x.kind.startswith("upload_") and not x.path:
            fail("請指定獨立的上傳子目錄", 422)
    return x


@router.get("/locations")
def locations(u=Depends(administrator)):
    with db() as c:
        rows = allrows(
            c,
            """select l.*,coalesce(s.state,'pending') as state,s.checked,s.error,
        (select count(*) from source_index i join source_links a on a.slot=i.slot where a.location=l.id and current_entry) as total,
        (select count(*) from source_index i join source_links a on a.slot=i.slot where a.location=l.id and current_entry and online and i.state='ready') as ready
        from locations l left join source_sync s on s.location=l.id order by created""",
        )
    return dict(
        sources=[x for x in rows if not x["kind"].startswith("upload_")],
        storage=fs.status(admin=True),
        token=bool(HF_TOKEN),
    )


def in_use(c, i):
    return one(
        c,
        """select 1 from repos r where place=%s and
    (exists(select 1 from versions where repo=r.id) or exists(select 1 from drafts where repo=r.id))""",
        i,
    ) or one(
        c,
        "select 1 from jobs where phase not in ('done','cancelled','failed') and (params->>'target'=%s or params->>'place'=%s or params->>'location'=%s)",
        i,
        i,
        i,
    )


def write_location(x, i=None):
    from . import catalog

    x = clean(x)
    with db() as c:
        if i:
            old = need(one(c, "select * from locations where id=%s for update", i))
            if old["kind"] != x.kind:
                fail("請另建不同類別的位置", 409)
            if (old["path"], old["revision"]) != (x.path, x.revision) and (
                in_use(c, i) or fs.preferred(c) == i
            ):
                fail("此位置為預設、已有模型或任務使用中，只可改顯示名稱", 409)
            if (old["path"], old["revision"]) != (x.path, x.revision):
                catalog.forget(c, i)
        if x.kind.startswith("upload_"):
            if x.label in ("本機", "異地 NAS") or one(
                c,
                "select 1 from locations where kind in ('upload_local','upload_nas') and label=%s and id<>%s",
                x.label,
                i or "",
            ):
                fail("上傳位置名稱已使用", 409)
            if not i or old["path"] != x.path:
                fs.bounded(lambda: fs.upload_folder(x.kind, x.path, create=True))
        if i:
            c.execute(
                "update locations set label=%s,path=%s,revision=%s where id=%s",
                (x.label, x.path, x.revision, i),
            )
        else:
            i = uid()
            c.execute(
                "insert into locations(id,kind,label,path,revision) values(%s,%s,%s,%s,%s)",
                (i, x.kind, x.label, x.path, x.revision),
            )
        if not x.kind.startswith("upload_"):
            catalog.schedule(c, i)
    catalog.wake.set()
    return {"id": i}


@router.post("/locations")
def add(x: Location, u=Depends(administrator)):
    return write_location(x)


@router.put("/locations/{i}")
def edit(i: str, x: Location, u=Depends(administrator)):
    return write_location(x, i)


@router.delete("/locations/{i}")
def remove(i: str, u=Depends(administrator)):
    with db() as c:
        need(one(c, "select id from locations where id=%s for update", i))
        if fs.preferred(c) == i or in_use(c, i):
            fail("請先更換預設位置、搬移相關模型或等待作業完成", 409)
        from . import catalog

        catalog.forget(c, i)
        c.execute("delete from locations where id=%s", (i,))
    return True


@router.put("/default/{i}")
def select_default(i: str, u=Depends(administrator)):
    with db() as c:
        fs.select_place(c, i)
        fs.checked_store(i)
        c.execute("update site_options set value=%s where key='upload'", (i,))
    return True
