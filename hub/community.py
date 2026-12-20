import re
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import Literal
from .core import db, allrows, one, public, member, viewer, version, fail, need, uid

router = APIRouter(prefix="/api")


@router.put("/marks/{kind}/{target}")
def mark(
    kind: Literal["like", "save", "follow", "subscribe"],
    target: str,
    on: bool,
    u=Depends(member),
):
    with db() as c:
        if kind == "follow":
            if target == u:
                fail("不能追蹤自己", 422)
            need(one(c, "select 1 from accounts where name=%s", target))
        else:
            one(c, "select id from repos where id=%s for share", target)
            public(c, target)
        if on:
            c.execute(
                "insert into marks(who,kind,target) values(%s,%s,%s) on conflict do nothing",
                (u, kind, target),
            )
        else:
            c.execute(
                "delete from marks where who=%s and kind=%s and target=%s",
                (u, kind, target),
            )
    return True


@router.get("/notifications")
def notifications(u=Depends(member)):
    with db() as c:
        return allrows(
            c,
            """select n.*,r.name,r.owner,v.tag from notices n join versions v on n.vid=v.id join repos r on v.repo=r.id
           where n.who=%s and v.published order by n.created desc limit 100""",
            u,
        )


@router.post("/notifications/read")
def read(u=Depends(member)):
    with db() as c:
        c.execute("update notices set seen=true where who=%s", (u,))
    return True


class Post(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    parent: str | None = None


@router.get("/v/{vid}/comments")
def comments(vid: str, u=Depends(viewer)):
    with db() as c:
        if not version(c, vid, u)["published"]:
            return []
        return allrows(
            c,
            "select * from comments where not hidden and vid=%s order by created",
            vid,
        )


@router.post("/v/{vid}/comments")
def comment(vid: str, x: Post, u=Depends(member)):
    with db() as c:
        v = version(c, vid, u)
        one(c, "select id from repos where id=%s for share", v["repo"])
        if not version(c, vid, u)["published"]:
            fail()
        if not x.text.strip():
            fail("請填寫內容", 422)
        users = {v["owner"]: "留言"}
        if x.parent:
            who = need(
                one(
                    c,
                    "select who from comments where id=%s and vid=%s and not hidden",
                    x.parent,
                    vid,
                )
            )["who"]
            users[who] = "回覆你"
        for name in re.findall(r"@([a-z0-9_-]{2,32})", x.text):
            users[name] = "提及你"
        c.execute(
            "insert into comments(id,vid,who,body,parent) values(%s,%s,%s,%s,%s)",
            (uid(), vid, u, x.text, x.parent),
        )
        for person, msg in users.items():
            if person != u:
                c.execute(
                    "insert into notices(id,who,vid,body) select %s,name,%s,%s from accounts where name=%s",
                    (uid(), vid, u + " " + msg, person),
                )
    return True


@router.patch("/comments/{i}")
def edit(i: str, x: Post, u=Depends(member)):
    with db() as c:
        need(
            one(
                c,
                "update comments set body=%s where id=%s and who=%s and not hidden returning id",
                x.text,
                i,
                u,
            )
        )
    return True


@router.delete("/comments/{i}")
def delete(i: str, u=Depends(member)):
    with db() as c:
        need(one(c, "delete from comments where id=%s and who=%s returning id", i, u))
    return True


class ListInfo(BaseModel):
    title: str = Field(min_length=1, max_length=90)
    shared: bool = False


class Entry(BaseModel):
    note: str = Field(default="", max_length=500)
    position: int = 0


@router.get("/collections")
def collections(author: str = "", u=Depends(viewer)):
    with db() as c:
        rows = allrows(
            c,
            "select * from collections where owner=%s and (shared or owner=%s) order by title",
            author or u,
            u,
        )
        for row in rows:
            row["items"] = allrows(
                c,
                """select i.*,r.name,r.owner,v.id vid,v.tag from items i join repos r on r.id=i.repo
               join lateral (select id,tag from versions where repo=r.id and published order by created desc limit 1) v on true
               where i.collection=%s order by position,r.name""",
                row["id"],
            )
        return rows


@router.post("/collections")
def add_list(x: ListInfo, u=Depends(member)):
    with db() as c:
        return one(
            c,
            "insert into collections values(%s,%s,%s,%s) returning id",
            uid(),
            u,
            x.title,
            x.shared,
        )


@router.put("/collections/{i}")
def revise_list(i: str, x: ListInfo, u=Depends(member)):
    with db() as c:
        need(
            one(
                c,
                "update collections set title=%s,shared=%s where id=%s and owner=%s returning id",
                x.title,
                x.shared,
                i,
                u,
            )
        )
    return True


@router.delete("/collections/{i}")
def del_list(i: str, u=Depends(member)):
    with db() as c:
        need(
            one(
                c, "delete from collections where id=%s and owner=%s returning id", i, u
            )
        )
    return True


@router.put("/collections/{i}/{repo}")
def add_item(i: str, repo: str, x: Entry, u=Depends(member)):
    with db() as c:
        need(one(c, "select id from collections where id=%s and owner=%s", i, u))
        one(c, "select id from repos where id=%s for share", repo)
        public(c, repo)
        c.execute(
            "insert into items values(%s,%s,%s,%s) on conflict(collection,repo) do update set position=excluded.position,note=excluded.note",
            (i, repo, x.note, x.position),
        )
    return True


@router.delete("/collections/{i}/{repo}")
def remove_item(i: str, repo: str, u=Depends(member)):
    with db() as c:
        need(one(c, "select id from collections where id=%s and owner=%s", i, u))
        c.execute("delete from items where collection=%s and repo=%s", (i, repo))
    return True
