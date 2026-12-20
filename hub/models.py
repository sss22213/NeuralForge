import hashlib, os, re, shutil
from typing import Literal
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from stream_zip import stream_zip, ZIP_64
from .core import (
    DATA,
    db,
    uid,
    guard,
    one,
    allrows,
    need,
    member,
    viewer,
    version,
    mine,
    fail,
    create_job,
    J,
)
from . import storage as fs

router = APIRouter(prefix="/api")


class FileSpec(BaseModel):
    path: str
    size: int


class Card(BaseModel):
    format: Literal["Safetensors", "GGUF", "LoRA"]
    task: str = Field(min_length=1, max_length=60)
    language: str = Field(max_length=100)
    license: str = Field(min_length=1, max_length=100)
    tags: str = Field(default="", max_length=300)
    base: str = Field(default="", max_length=150)
    relation: str = Field(default="", max_length=60)
    quant: str = Field(default="", max_length=80)
    hardware: str = Field(default="", max_length=200)
    benchmark: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=500)
    readme: str = Field(min_length=1, max_length=150000)


class Draft(BaseModel):
    name: str = Field(pattern="^[a-zA-Z0-9一-鿿][a-zA-Z0-9一-鿿_.-]{0,95}$")
    tag: str = Field(pattern="^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,60}$")
    place: str = Field(default="", max_length=64)
    files: list[FileSpec]
    card: Card


def new_draft(c, u, name, tag, place, plan, card, i=None):
    fs.plan_ok(plan)
    explicit = bool(place)
    place = fs.select_place(c, place)
    c.execute(
        "insert into repos(id,owner,name,place) values(%s,%s,%s,%s) on conflict(owner,name) do nothing",
        (uid(), u, name, place),
    )
    r = one(c, "select * from repos where owner=%s and name=%s for update", u, name)
    if r["place"] == "index":
        fail("來源模型為唯讀，請使用其他名稱", 409)
    if r["place"] != place:
        if not one(
            c,
            "select 1 from versions where repo=%s union all select 1 from drafts where repo=%s limit 1",
            r["id"],
            r["id"],
        ):
            c.execute("update repos set place=%s where id=%s", (place, r["id"]))
        elif explicit:
            fail("同名模型庫已有儲存位置，請先搬移或使用其他名稱", 409)
    if one(c, "select 1 from versions where repo=%s and tag=%s", r["id"], tag):
        fail("版本名稱已使用", 409)
    prev = one(c, "select * from drafts where repo=%s and tag=%s", r["id"], tag)
    if prev:
        if prev["plan"] != plan or prev["card"] != card:
            fail("同名草稿已存在，請繼續上傳或更換版本", 409)
        return prev
    return one(
        c,
        "insert into drafts(id,repo,tag,card,plan) values(%s,%s,%s,%s,%s) returning *",
        i or uid(),
        r["id"],
        tag,
        J(card),
        J(plan),
    )


def get_draft(c, i, u):
    return need(
        one(
            c,
            "select d.*,r.name,r.place from drafts d join repos r on d.repo=r.id where d.id=%s and r.owner=%s",
            i,
            u,
        )
    )


@router.post("/drafts")
def start(x: Draft, u=Depends(member)):
    with db() as c:
        if sum(f.size for f in x.files) > shutil.disk_usage(DATA).free and not one(
            c,
            "select 1 from drafts d join repos r on r.id=d.repo where r.owner=%s and r.name=%s and d.tag=%s",
            u,
            x.name,
            x.tag,
        ):
            fail("本機空間不足", 507)
        d = new_draft(
            c,
            u,
            x.name,
            x.tag,
            x.place,
            [f.model_dump() for f in x.files],
            x.card.model_dump(),
        )
        return draft_info(c, d)


def draft_info(c, d):
    return {
        **d,
        "chunk": fs.PART,
        "received": {
            f"{a['idx']}-{a['part']}": a["sha"]
            for a in allrows(c, "select * from parts where draft=%s", d["id"])
        },
    }


@router.get("/drafts")
def drafts(u=Depends(member)):
    with db() as c:
        return allrows(
            c,
            "select d.*,r.name,r.place from drafts d join repos r on r.id=d.repo where owner=%s order by d.created desc",
            u,
        )


@router.get("/drafts/{i}")
def inspect(i: str, u=Depends(member)):
    with db() as c:
        return draft_info(c, get_draft(c, i, u))


@router.delete("/drafts/{i}")
def discard(i: str, u=Depends(member)):
    with guard(i, False), db() as c:
        d = get_draft(c, i, u)
        if d["stage"] == "checking":
            fail("正在檢查", 409)
        c.execute("delete from drafts where id=%s", (i,))
        shutil.rmtree(DATA / "pending" / i, ignore_errors=True)
    return True


@router.put("/drafts/{i}/{idx}/{part}")
async def put(
    i: str, idx: int, part: int, request: Request, sha: str, u=Depends(member)
):
    from starlette.concurrency import run_in_threadpool

    with db() as c:
        d = get_draft(c, i, u)
    if d["stage"] != "upload" or not 0 <= idx < len(d["plan"]) or part < 0:
        fail("無法寫入此分段", 409)
    x = d["plan"][idx]
    offset = part * fs.PART
    length = min(fs.PART, x["size"] - offset)
    if length <= 0 or request.headers.get("content-length") != str(length):
        fail("分段大小不符", 422)
    data = await request.body()

    def save():
        if len(data) != length or hashlib.sha256(data).hexdigest() != sha:
            fail("校驗失敗", 422)
        with guard(i), db() as c:
            if get_draft(c, i, u)["stage"] != "upload":
                fail("草稿已鎖定", 409)
            p = fs.file_at(DATA / "pending" / i, x["path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("r+b" if p.exists() else "wb") as f:
                f.seek(offset)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            c.execute(
                "insert into parts values (%s,%s,%s,%s) on conflict(draft,idx,part) do update set sha=excluded.sha",
                (i, idx, part, sha),
            )
        return True

    return await run_in_threadpool(save)


@router.post("/drafts/{i}/finish")
def finish(i: str, u=Depends(member)):
    with guard(i, False), db() as c:
        d = get_draft(c, i, u)
        if d["stage"] == "checking":
            fail("已排入檢查", 409)
        if one(c, "select count(*) as n from parts where draft=%s", i)["n"] != sum(
            (x["size"] + fs.PART - 1) // fs.PART for x in d["plan"]
        ):
            fail("還有檔案未傳完", 409)
        c.execute("update drafts set stage='checking',error='' where id=%s", (i,))
        return create_job(
            c,
            u,
            "store",
            {"draft": i, "title": d["name"] + " · " + d["tag"]},
            phase="saving",
        )


def clean_card(c, v, u):
    a = dict(v["card"])
    if re.fullmatch("[a-f0-9]{32}", a.get("base", "")):
        base = one(
            c,
            """select v.id,r.name,r.owner,v.tag from versions v join repos r on r.id=v.repo where v.id=%s and (v.published or r.owner=%s)""",
            a["base"],
            u,
        )
        a["base"] = base["id"] if base else ""
        if base:
            a["baseTitle"] = base["owner"] + "/" + base["name"] + " @" + base["tag"]
    return a


def metrics(c, repo, u):
    return one(
        c,
        """select count(*) filter(where kind='like') likes,
      count(*) filter(where kind='like' and created>now()-interval '7 days') week,
      coalesce(array_agg(kind) filter(where who=%s),'{}') marks,
      (select count(*) from downloads d join versions v on v.id=d.vid where v.repo=%s and v.published) downloads
      from marks where target=%s""",
        u,
        repo,
        repo,
    )


@router.get("/models")
def browse(
    q: str = "",
    sort: str = "latest",
    scope: str = "public",
    author: str = "",
    task: str = "",
    fmt: str = "",
    lang: str = "",
    license: str = "",
    base: str = "",
    chat: bool = False,
    page: int = 1,
    u=Depends(viewer),
):
    with db() as c:
        rows = allrows(
            c,
            """with visible as (
         select distinct on (r.id) v.id,r.id repo,r.name,r.owner,v.tag,v.created,v.published,v.card,v.runtime is not null chat,v.behavior->>'state' behavior,
           case when si.online=false then 'offline' else si.state end as source_state,
           case when r.owner=%s then l.label end as source_label,
           (select sum((f->>'size')::bigint) from jsonb_array_elements(v.files) f)::bigint bytes
         from repos r join versions v on v.repo=r.id
         left join source_index si on si.vid=v.id left join locations l on l.id=si.location
         where ((%s='mine' and r.owner=%s) or (%s<>'mine' and v.published)) order by r.id,v.created desc)
        select a.*,coalesce(l.likes,0) likes,coalesce(l.week,0) week,coalesce(l.marks,'{}') marks,coalesce(d.n,0) downloads
        from visible a left join (
          select target,count(*) filter(where kind='like') likes,count(*) filter(where kind='like' and created>now()-interval '7 days') week,
          array_agg(kind) filter(where who=%s) marks from marks group by target
        ) l on l.target=a.repo left join (select v.repo,count(*) n from versions v join downloads d on d.vid=v.id where v.published group by v.repo) d on d.repo=a.repo""",
            u,
            scope,
            u,
            scope,
            u,
        )
        out = []
        opts = {k: set() for k in ["format", "task", "language", "license", "base"]}
        q = q.strip().casefold()
        for v in rows:
            if (
                author
                and v["owner"] != author
                or scope == "saved"
                and "save" not in v["marks"]
            ):
                continue
            a = clean_card(c, v, u)
            v["card"] = a
            for k in opts:
                if k in a and a[k]:
                    opts[k].add(a.get("baseTitle", a[k]) if k == "base" else a[k])
            if (
                any(
                    f and f != key
                    for f, key in [
                        (task, a["task"]),
                        (fmt, a["format"]),
                        (lang, a["language"]),
                        (license, a["license"]),
                        (base, a.get("baseTitle", a.get("base", ""))),
                    ]
                )
                or chat
                and not v["chat"]
            ):
                continue
            name = v["name"].casefold()
            if (
                q
                and q
                not in (
                    v["owner"]
                    + "/"
                    + name
                    + " "
                    + (v["source_label"] or "")
                    + " "
                    + " ".join(str(x) for x in a.values())
                ).casefold()
            ):
                continue
            v["rank"] = 2 if name == q else int(name.startswith(q))
            a["readme"] = a.get("readme", "")[:280]
            out.append(v)

        def key(v):
            return (
                (v["rank"],)
                + tuple(
                    v[k]
                    for k in {
                        "popular": ["week", "downloads"],
                        "likes": ["likes"],
                        "downloads": ["downloads"],
                    }.get(sort, [])
                )
                + (v["created"],)
            )

        out.sort(key=key, reverse=True)
        pos = max(0, page - 1) * 18
        return {
            "items": out[pos : pos + 18],
            "total": len(out),
            "options": {k: sorted(t) for k, t in opts.items()},
        }


@router.get("/v/{vid}")
def detail(vid: str, u=Depends(viewer)):
    with db() as c:
        x = version(c, vid, u)
        x["card"] = clean_card(c, x, u)
        x["versions"] = allrows(
            c,
            "select id,tag,created,published,card->>'notes' notes from versions where repo=%s and (published or %s) order by created desc",
            x["repo"],
            x["owner"] == u,
        )
        if x["place"] == "index":
            info = one(
                c,
                """select case when not current_entry then i.state when not i.online then 'offline' else i.state end as state,l.label,i.error
                from source_index i join locations l on l.id=i.location where i.vid=%s""",
                vid,
            )
            x["source_state"] = info["state"]
            if x["owner"] == u:
                x.update(source_label=info["label"], source_error=info["error"])
        x["chat"] = bool(x.pop("runtime"))
        x.update(metrics(c, x["repo"], u))
        if x["owner"] != u:
            x.pop("place")
        return x


@router.post("/v/{vid}/visibility")
def visibility(vid: str, publish: bool, u=Depends(member)):
    with db() as c:
        x = version(c, vid, u, True)
        r = x["repo"]
        mine(c, r, u, True)
        if publish:
            from . import catalog

            catalog.require(c, x)
            if not x["card"]["license"].strip():
                fail("請先填寫授權", 422)
            if one(
                c,
                "update versions set published=true where id=%s and not published returning id",
                vid,
            ):
                c.execute(
                    """insert into notices(id,who,vid,body) select md5(random()::text||who),who,%s,'發佈新版本'
                from (select distinct who from marks where (kind='subscribe' and target=%s or kind='follow' and target=%s) and who!=%s) f""",
                    (vid, r, u, u),
                )
        else:
            c.execute("update versions set published=false where repo=%s", (r,))
            c.execute(
                "update comments set hidden=true where vid in (select id from versions where repo=%s)",
                (r,),
            )
            c.execute(
                "delete from notices where vid in (select id from versions where repo=%s)",
                (r,),
            )
            c.execute("delete from items where repo=%s", (r,))
            c.execute("delete from marks where target=%s", (r,))
            c.execute(
                "update jobs set cancel=true where vid in (select id from versions where repo=%s) and owner<>%s and phase in ('queued','ready','preparing','running','offline','dispatching')",
                (r, u),
            )
    return True


def managed(v):
    if v["place"] == "index":
        fail("來源模型為唯讀，請在來源設定管理", 409)


@router.post("/v/{vid}/move")
def move(vid: str, place: str, u=Depends(member)):
    with db() as c:
        v = version(c, vid, u, True)
        managed(v)
        place = fs.select_place(c, place)
        fs.checked_store(place)
        return create_job(
            c, u, "move", {"repo": v["repo"], "place": place}, vid, "saving"
        )


@router.post("/v/{vid}/restore")
def restore(
    vid: str,
    tag: str = __import__("fastapi").Query(pattern="^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,60}$"),
    u=Depends(member),
):
    with db() as c:
        managed(version(c, vid, u, True))
        return create_job(c, u, "restore", {"tag": tag}, vid, "saving")


@router.delete("/v/{vid}")
def remove(vid: str, u=Depends(member)):
    with db() as c:
        v = version(c, vid, u, True)
        managed(v)
        with guard("repo" + v["repo"], False):
            mine(c, v["repo"], u, True)
            if one(
                c,
                "select 1 from jobs where (vid=%s or params->>'base'=%s) and phase not in ('done','failed','cancelled')",
                vid,
                vid,
            ) or one(c, "select 1 from versions where card->>'base'=%s", vid):
                fail("仍有衍生版本或工作引用", 409)
            c.execute("delete from versions where id=%s", (vid,))
            c.execute("delete from notices where vid=%s", (vid,))
            c.execute("delete from comments where vid=%s", (vid,))
    return True


@router.api_route("/v/{vid}/download/{idx}", methods=["HEAD", "GET"])
def download(request: Request, vid: str, idx: int, u=Depends(viewer)):
    with db() as c:
        v = version(c, vid, u)
        if not -1 <= idx < len(v["files"]):
            fail()

        def inspect_files():
            root = fs.locate(v)
            files = [
                (x, fs.file_at(root, x["path"]))
                for x in (v["files"] if idx == -1 else [v["files"][idx]])
            ]
            if any(not p.is_file() or p.stat().st_size != x["size"] for x, p in files):
                fail("檔案離線或不完整", 503)
            return files

        if v["place"] == "index":
            from . import catalog

            response = catalog.download(catalog.require(c, v), v, idx, request)
        else:
            files = (
                inspect_files()
                if v["place"] == "local"
                else fs.bounded(inspect_files, 8)
            )
            if idx >= 0:
                x, p = files[0]
                response = FileResponse(
                    p,
                    filename=p.name,
                    media_type="application/octet-stream",
                    headers={"ETag": '"' + x["sha256"] + '"'},
                )
            else:

                def chunks(path):
                    with path.open("rb") as f:
                        while buf := f.read(1024 * 1024):
                            yield buf

                import datetime

                items = (
                    (x["path"], datetime.datetime.now(), 0o100644, ZIP_64, chunks(p))
                    for x, p in files
                )
                response = StreamingResponse(
                    stream_zip(items),
                    media_type="application/zip",
                    headers={
                        "Content-Disposition": f'attachment; filename="model-{v["tag"]}.zip"'
                    },
                )
        if request.method == "GET" and v["published"]:
            visitor = request.cookies.get("visitor", "")
            key = (
                "user-" + u
                if u
                else visitor
                if re.fullmatch("[a-f0-9]{32}", visitor)
                else uid()
            )
            if not u:
                response.set_cookie(
                    "visitor", key, max_age=86400, httponly=True, samesite="lax"
                )
            c.execute(
                "insert into downloads(vid,visitor) values(%s,%s) on conflict(vid,visitor) do update set created=now() where downloads.created<now()-interval '24 hours'",
                (vid, key),
            )
        return response


@router.put("/v/{vid}/metadata")
def metadata(vid: str, card: Card, u=Depends(member)):
    with db() as c:
        x = version(c, vid, u, True)
        with guard("repo" + x["repo"], False):
            mine(c, x["repo"], u, True)
            x = version(c, vid, u, True)
            if x["published"]:
                fail("已公開，請建立新版", 409)
            a = card.model_dump()
            for key in ("format", "base", "relation"):
                a[key] = x["card"].get(key, "")
            if x["place"] != "index":
                fs.manifest(fs.checked_store(x["place"]) / vid, {**x, "card": a})
            elif x["card"]["format"] == "LoRA" and card.base:
                base = version(c, card.base, u)
                if base["card"]["format"] != "Safetensors":
                    fail("Adapter 必須搭配原始底模版本", 422)
                a["base"] = card.base
            c.execute("update versions set card=%s where id=%s", (J(a), vid))
    return True
