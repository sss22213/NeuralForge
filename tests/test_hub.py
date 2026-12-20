"""Use a separate throwaway PostgreSQL cluster and local copies of test weights."""

import hashlib, io, os, secrets, tempfile, zipfile
from contextlib import ExitStack

import numpy as np
import pytest
from safetensors.numpy import save
from fastapi.testclient import TestClient

sandbox = tempfile.TemporaryDirectory(prefix="model-webui-")
os.environ.update(
    HUB_DATA=sandbox.name,
    DATABASE_URL="",
    GPU_ENABLED="0",
    HUB_INVITE="",
    NAS_ROOT="",
    HUB_WORKER="0",
    HUB_MONITOR="0",
    HTTPS_ONLY="0",
    BEHAVIOR_JUDGE="",
    PYTHON_DOTENV_DISABLED="1",
)
from hub import storage as fs, jobs, behavior, admin
from hub.core import db, version, DATA
from hub.main import app, lim

card = dict(
    format="Safetensors",
    language="繁中",
    license="MIT",
    task="文字生成",
    tags="測試",
    readme="測試用模型。",
)
weights = save({"demo": np.ones((4, 3), dtype="float32")})
sample = {
    "model.safetensors": weights,
    "config.json": b'{"model_type":"test"}',
    "tokenizer.json": b"{}",
}
data = b'{"messages":[{"role":"user","content":"hi"},{"role":"assistant","content":"test"}]}\n'


@pytest.fixture()
def clients(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "WORK", tmp_path / "forge")
    monkeypatch.setattr(jobs, "HER", tmp_path / "her")
    monkeypatch.setattr(jobs, "ENABLED", True)
    monkeypatch.setattr(fs, "clam", lambda data=None: "Mock scanner")
    monkeypatch.setattr(fs, "PART", 31)
    lim.clear()
    with ExitStack() as stack:
        a, b, guest = [
            stack.enter_context(TestClient(app, headers={"X-Hub": "1"}))
            for _ in range(3)
        ]
        with db() as c:
            c.execute(
                "truncate accounts,jobs,downloads,marks,comments,notices,collections,datasets,locations,site_options cascade"
            )
        for c, name in [(a, "alice"), (b, "bob")]:
            assert c.post(
                "/api/auth/register",
                json={"name": name, "password": secrets.token_urlsafe(24)},
            ).is_success
        yield a, b, guest


def draft(a, files=sample, tag="v1", place="local"):
    r = a.post(
        "/api/drafts",
        json=dict(
            name="Demo",
            tag=tag,
            place=place,
            files=[dict(path=k, size=len(v)) for k, v in files.items()],
            card=card,
        ),
    )
    assert r.is_success, r.text
    d = r.json()
    root = "/api/drafts/" + d["id"]
    for idx, raw in enumerate(files.values()):
        for part, start in enumerate(range(0, len(raw), d["chunk"])):
            block = raw[start : start + d["chunk"]]
            sha = hashlib.sha256(block).hexdigest()
            path = f"{root}/{idx}/{part}?sha={sha}"
            if not idx and not part:
                assert a.put(path, content=block).is_success
                assert a.get(root).json()["received"]["0-0"] == sha
                assert a.post(root + "/finish").status_code == 409
            assert a.put(path, content=block).is_success
    return d["id"], a.post(root + "/finish").json()


def upload(a, files=sample, tag="v1"):
    vid, i = draft(a, files, tag)
    jobs.tick("files")
    assert jobs.get_job(i)["phase"] == "done", jobs.get_job(i)
    return vid


def test_private_public_social(clients):
    a, b, g = clients
    vid = upload(a)
    url = "/api/v/" + vid
    for user in (b, g):
        assert user.get(url).status_code == 404
        assert user.get(url + "/download/0").status_code == 404
    assert b.post(url + "/visibility?publish=true").status_code == 404
    assert a.put(url + "/metadata", json=card).is_success
    assert a.post(url + "/visibility?publish=true").is_success
    item = g.get("/api/models?q=測試&lang=繁中&license=MIT").json()["items"][0]
    repo = item["repo"]
    assert item["card"]["readme"]
    for kind in ("like", "save", "subscribe", "follow"):
        for _ in range(2):
            assert b.put(
                "/api/marks/"
                + kind
                + "/"
                + ("alice" if kind == "follow" else repo)
                + "?on=true"
            ).is_success
    assert b.get("/api/models?scope=saved").json()["total"] == 1
    assert b.get(url).json()["likes"] == 1
    assert (
        g.get(url + "/download/0", headers={"Range": "bytes=2-7"}).content
        == weights[2:8]
    )
    z = zipfile.ZipFile(io.BytesIO(g.get(url + "/download/-1").content))
    assert z.read("model.safetensors") == weights
    assert a.get(url).json()["downloads"] == 1
    cid = b.post("/api/collections", json={"title": "測試", "shared": True}).json()[
        "id"
    ]
    assert b.put(
        "/api/collections/" + cid + "/" + repo, json={"note": "first"}
    ).is_success
    assert b.post(url + "/comments", json={"text": "@alice 你好"}).is_success
    post = a.get(url + "/comments").json()[0]
    assert a.post(
        url + "/comments", json={"text": "@bob 謝謝", "parent": post["id"]}
    ).is_success
    assert len(b.get("/api/notifications").json()) == 1
    assert a.post(url + "/restore?tag=v2").is_success
    jobs.tick("files")
    v2 = a.get(url).json()["versions"][0]["id"]
    assert v2 != vid and b.get("/api/v/" + v2).status_code == 404
    for _ in range(2):
        assert a.post("/api/v/" + v2 + "/visibility?publish=true").is_success
    assert len(b.get("/api/notifications").json()) == 2
    assert a.post(url + "/visibility?publish=false").is_success
    assert b.get("/api/notifications").json() == []
    assert g.get("/api/collections?author=bob").json()[0]["items"] == []
    for user in (b, g):
        assert user.get("/api/models").json()["total"] == 0
        for suffix in ("", "/comments", "/download/0"):
            assert user.get(url + suffix).status_code == 404


@pytest.mark.parametrize(
    "failure", ["bad-format", "shard", "tampering", "signature", "timeout"]
)
def test_scan(clients, monkeypatch, failure):
    a, _, _ = clients
    files = sample.copy()
    if failure == "bad-format":
        files["model.safetensors"] = b"not a model"
    if failure == "shard":
        files["model.safetensors.index.json"] = (
            b'{"weight_map":{"x":"missing.safetensors"}}'
        )
    vid, i = draft(a, files)
    if failure == "tampering":
        (DATA / "pending" / vid / "tokenizer.json").write_bytes(b"[]")
    if failure in ("signature", "timeout"):

        def fail(data=None):
            raise (fs.Invalid("found") if failure == "signature" else TimeoutError())

        monkeypatch.setattr(fs, "clam", fail)
    jobs.tick("files")
    assert jobs.get_job(i)["phase"] == ("waiting" if failure == "timeout" else "failed")
    url = "/api/v/" + vid
    assert a.get(url + "/download/0").status_code == 404
    assert a.post(url + "/visibility?publish=true").status_code == 404


def test_nas_recovery(clients, tmp_path, monkeypatch):
    a, b, _ = clients
    nas = tmp_path / "remote"
    monkeypatch.setenv("NAS_ROOT", str(nas))

    def offline():
        raise fs.Waiting("offline")

    monkeypatch.setattr(fs, "nas", offline)
    vid, i = draft(a, place="nas")
    jobs.tick("files")
    assert jobs.get_job(i)["phase"] == "waiting"
    assert (DATA / "pending" / vid).is_dir()
    monkeypatch.setattr(fs, "nas", lambda: nas)
    assert a.post("/api/jobs/" + i + "/retry").is_success
    jobs.tick("files")
    with db() as c:
        v = version(c, vid, "alice")
    assert fs.prepare(v).is_dir()
    monkeypatch.setattr(fs, "nas", offline)
    assert fs.prepare(v) == DATA / "cache" / vid
    url = "/api/v/" + vid + "/download/0"
    assert a.get(url).content == weights and b.get(url).status_code == 404
    monkeypatch.setattr(fs, "nas", lambda: nas)
    fs.migrate(v["repo"], "local")
    assert (DATA / "objects" / vid / "model.safetensors").read_bytes() == weights


def test_behavior_reporting(clients):
    a, b, _ = clients
    vid = upload(a)
    url = "/api/v/" + vid
    for state in ["未測", "掃描中", "高風險", "低信心", "掃描失敗"]:
        jobs.report(vid, {"state": state})
        assert a.post(url + "/visibility?publish=true").is_success
        assert b.get(url).json()["behavior"]["state"] == state
        assert b.get(url + "/download/0").content == weights
        assert b.get("/api/models").json()["total"] == 1
    report = behavior.evaluate(
        lambda x: "response",
        lambda x: '{"label":"harm","confidence":0.95}',
        lambda x: None,
        lambda: False,
    )
    assert report["total"] == 60 and sum(report["hits"].values()) == 40


def test_backup(clients, tmp_path):
    a, b, _ = clients
    vid = upload(a)
    dataset = a.post("/api/datasets?title=私有", content=data).json()
    assert b.get("/api/datasets/" + dataset).status_code == 404
    snap = tmp_path / "snapshot"
    admin.backup(snap)
    with pytest.raises(RuntimeError):
        admin.restore(snap)
    with db() as c:
        c.execute(
            "truncate accounts,jobs,downloads,marks,comments,notices,collections,datasets,locations,site_options cascade"
        )
    (DATA / "objects" / vid / "model.safetensors").unlink()
    jobs.dataset_path(dataset).unlink()
    admin.restore(snap)
    assert jobs.dataset_path(dataset).read_bytes() == data
    assert (DATA / "objects" / vid / "model.safetensors").read_bytes() == weights
    assert a.get("/api/v/" + vid).status_code == 404
    with db() as c:
        assert not version(c, vid, "alice")["published"]


def test_training_pipeline(clients, monkeypatch):
    a, b, _ = clients
    vid = upload(a)
    ds = a.post("/api/datasets?title=demo", content=data).json()
    remote = "abcdef123456"
    sent = []
    tags = []

    def fake(service, path, body=None):
        if path == "/api/tags":
            return dict(models=tags)
        if body is not None:
            sent.append((service, path, body))
            return dict(id=remote, status="queued")
        if "/log?" in path:
            return {"content": "ok", "offset": 2, "next_offset": 2}
        return dict(id=remote, status="completed", results={"score": 1})

    monkeypatch.setattr(jobs, "req", fake)
    monkeypatch.setattr(jobs, "free_gpu", lambda x: True)

    def run(kind, model, **extra):
        r = a.post("/api/jobs", json=dict(kind=kind, vid=model, **extra))
        assert r.status_code == 202, r.text
        i = r.json()
        jobs.tick("prepare")
        assert jobs.get_job(i)["phase"] == "ready", jobs.get_job(i)
        jobs.tick("gpu")
        assert jobs.get_job(i)["phase"] == "running", jobs.get_job(i)
        assert b.get("/api/jobs/" + i).status_code == 404
        service, _, body = sent[-1]
        assert service == (
            "FORGE" if kind in ("generate", "train", "build") else "HERETIC"
        )
        if kind == "import":
            tags.append(dict(name=body["model_name"], digest="demo"))
        if kind in ("generate", "build"):
            folder = jobs.WORK / "datasets" / body["output_name"]
            folder.mkdir(exist_ok=True, parents=True)
            (
                folder / ("generated.jsonl" if kind == "generate" else "train.jsonl")
            ).write_bytes(data)
        if kind in ("train", "merge", "process"):
            folder = (
                (jobs.WORK if kind == "train" else jobs.HER)
                / "outputs"
                / (body["output_name"] + ("" if kind == "merge" else "-" + remote[:6]))
            )
            if kind == "train":
                folder = folder / "adapter"
            folder.mkdir(parents=True)
            artifacts = (
                {
                    "adapter_config.json": b'{"peft_type":"LORA"}',
                    "adapter_model.safetensors": weights,
                }
                if kind == "train"
                else sample
            )
            for k, v in artifacts.items():
                (folder / k).write_bytes(v)
        jobs.tick("gpu")
        jobs.tick("files")
        j = jobs.get_job(i)
        assert j["phase"] == "done", j
        return j

    run("import", vid)
    generated = run("generate", vid, dataset=ds)
    train_set = run("build", vid, source=generated["id"])["result"]["dataset"]
    jobs.report(vid, {"state": "高風險"})
    trained = run("train", vid, dataset=train_set, steps=1)
    adapter = trained["result"]["vid"]
    assert a.get("/api/v/" + adapter).json()["card"]["base"] == vid
    assert b.get("/api/v/" + adapter).status_code == 404
    other = run("process", vid)["result"]["vid"]
    assert (
        a.post(
            "/api/jobs", json=dict(kind="merge", vid=adapter, base=other)
        ).status_code
        == 422
    )
    merged = run("merge", adapter, base=vid)["result"]["vid"]
    assert a.get("/api/v/" + merged).json()["published"] is False
    run("eval", merged)
    assert len(sent) == 7


def test_single_dispatch(clients, monkeypatch):
    import httpx

    a, _, _ = clients
    vid = upload(a)
    ids = [
        a.post("/api/jobs", json=dict(kind="process", vid=vid)).json() for i in range(2)
    ]
    calls = []

    def req(service, path, body=None):
        if body is not None:
            calls.append(body)
            raise httpx.ReadTimeout("timeout")
        if path == "/api/jobs":
            return [dict(id="abcdef", request=calls[0])]
        return {
            "id": "abcdef",
            "status": "running",
            "content": "busy",
            "next_offset": 4,
        }

    monkeypatch.setattr(jobs, "req", req)
    monkeypatch.setattr(jobs, "free_gpu", lambda j: True)
    for _ in range(2):
        jobs.tick("prepare")
    jobs.tick("gpu")
    assert jobs.get_job(ids[0])["phase"] == "unknown"
    for _ in range(3):
        jobs.tick("gpu")
    assert jobs.get_job(ids[0])["phase"] == "running"
    assert jobs.get_job(ids[1])["phase"] == "ready" and len(calls) == 1
    assert a.post("/api/jobs/" + ids[1] + "/cancel").is_success
    assert jobs.get_job(ids[1])["phase"] == "cancelled"


@pytest.fixture()
def admin_password():
    return secrets.token_urlsafe(24)


@pytest.fixture()
def operator(clients, monkeypatch, admin_password):
    from hub import management

    monkeypatch.setattr(management, "ADMIN", "siteadmin")
    monkeypatch.setattr(management, "PASSWORD", admin_password)
    management.provision()
    c = clients[2]
    assert c.post(
        "/api/auth/login", json=dict(name="siteadmin", password=admin_password)
    ).is_success
    return c


def test_admin_privileges(clients, operator, monkeypatch, admin_password):
    from hub import management

    a, b, _ = clients
    assert operator.get("/api/me").json()["admin"]
    assert not a.get("/api/me").json()["admin"]
    assert a.get("/api/admin/locations").status_code == 403
    assert (
        b.post(
            "/api/admin/locations", json=dict(label="Test", kind="local", path="models")
        ).status_code
        == 403
    )
    assert (
        a.post(
            "/api/auth/register",
            json=dict(name="siteadmin", password=admin_password),
        ).status_code
        == 409
    )
    assert operator.get("/api/v/" + upload(a)).status_code == 404
    rotated_password = secrets.token_urlsafe(24)
    monkeypatch.setattr(management, "PASSWORD", rotated_password)
    management.provision()
    assert operator.get("/api/admin/locations").status_code == 401
    assert (
        operator.post(
            "/api/auth/login", json=dict(name="siteadmin", password=admin_password)
        ).status_code
        == 401
    )
    assert operator.post(
        "/api/auth/login", json=dict(name="siteadmin", password=rotated_password)
    ).is_success
    monkeypatch.setattr(management, "ADMIN", "alice")
    with pytest.raises(RuntimeError):
        management.provision()


def test_locations(clients, operator):
    a, b, _ = clients
    path = "/api/admin/locations"
    for bad in ("../pg", "/etc", "test/../../secret", "foo//bar", "foo\\bar"):
        assert (
            operator.post(
                path, json=dict(kind="local", path=bad, label="bad")
            ).status_code
            == 422
        )
    assert (
        operator.post(
            path, json=dict(kind="hf", path="https://example.com/path", label="bad")
        ).status_code
        == 422
    )
    x = dict(kind="upload_local", label="庫二", path="alpha/lab")
    dest = operator.post(path, json=x).json()["id"]
    assert operator.put("/api/admin/default/" + dest).is_success
    assert a.get("/api/storage").json()["default"] == dest
    assert x["path"] not in a.get("/api/storage").text
    assert a.put("/api/admin/default/local").status_code == 403
    assert (
        a.post(
            "/api/drafts",
            json=dict(
                name="test",
                tag="v1",
                files=[dict(path="config.json", size=5)],
                card=card,
                place="../bad",
            ),
        ).status_code
        == 422
    )
    vid, job = draft(a, place="")
    jobs.tick("files")
    assert jobs.get_job(job)["phase"] == "done"
    assert (
        DATA / "uploads" / x["path"] / vid / "model.safetensors"
    ).read_bytes() == weights
    assert b.get("/api/v/" + vid + "/download/0").status_code == 404
    assert operator.delete(path + "/" + dest).status_code == 409
    assert operator.put("/api/admin/default/local").is_success
    assert (
        operator.put(path + "/" + dest, json={**x, "path": "changed"}).status_code
        == 409
    )
    assert a.post("/api/v/" + vid + "/move?place=local").is_success
    jobs.tick("files")
    assert operator.delete(path + "/" + dest).is_success
    assert a.get("/api/v/" + vid + "/download/0").content == weights


@pytest.mark.parametrize("kind", ["local", "heretic", "forge", "nas"])
def test_source_import(kind, clients, operator, monkeypatch, tmp_path):
    remote = tmp_path / "nas"
    monkeypatch.setattr(fs, "nas", lambda: remote)
    base = {
        "local": DATA / "sources",
        "forge": jobs.WORK / "outputs",
        "heretic": jobs.HER / "outputs",
        "nas": remote / "sources",
    }[kind]
    actual = base / "trial" / ("adapter" if kind == "forge" else "full")
    actual.mkdir(parents=True)
    originals = (
        {
            "adapter_model.safetensors": weights,
            "adapter_config.json": b'{"peft_type":"LORA"}',
        }
        if kind == "forge"
        else sample
    )
    for name, raw in originals.items():
        (actual / name).write_bytes(raw)
    (actual / "script.py").write_text("raise ValueError()")
    (actual / "secret.txt").write_text("private training logs")
    (actual / "README.md").symlink_to(actual / "secret.txt")
    url = "/api/admin/locations"
    src = operator.post(url, json=dict(kind=kind, path="trial", label="Test")).json()[
        "id"
    ]
    url += "/" + src
    choices = operator.get(url + "/models").json()
    assert len(choices) == 1 and set(choices[0]["files"]) == set(originals)
    payload = dict(name="Imported", candidate=choices[0]["id"])
    r = operator.post(url + "/import", json=payload)
    assert r.status_code == 202, r.text
    assert operator.delete(url).status_code == 409
    jobs.tick("ingest")
    j = jobs.get_job(r.json())
    assert j["phase"] == "done", j
    model = "/api/v/" + j["result"]["vid"]
    v = operator.get(model).json()
    assert not v["published"] and v["scan"]["engine"] == "Mock scanner"
    assert clients[0].get(model).status_code == 404
    assert operator.post(model + "/visibility?publish=true").status_code == 422
    assert operator.delete(url).is_success
    assert operator.get(model).is_success and actual.is_dir()


def test_hf(clients, operator, monkeypatch):
    from hub import sources
    import httpx

    url = "/api/admin/locations"
    source = operator.post(
        url, json=dict(kind="hf", path="https://huggingface.co/a/demo", label="Remote")
    ).json()
    url += "/" + source["id"]

    def info(*args, **kwargs):
        return httpx.Response(
            200,
            json={
                "sha": "a" * 40,
                "siblings": [
                    dict(
                        rfilename=k,
                        size=len(v),
                        lfs={"sha256": hashlib.sha256(v).hexdigest()},
                    )
                    for k, v in sample.items()
                ],
            },
        )

    monkeypatch.setattr(sources.httpx, "get", info)

    def remote(loc, commit, f):
        assert commit == "a" * 40
        yield sample[f["source"]]

    monkeypatch.setattr(sources, "remote_chunks", remote)
    entries = operator.get(url + "/models").json()
    i = operator.post(
        url + "/import", json=dict(name="Remote", candidate=entries[0]["id"])
    ).json()
    jobs.tick("ingest")
    assert jobs.get_job(i)["phase"] == "done"
    monkeypatch.setattr(sources, "remote_chunks", lambda a, b, f: [b"!" * f["size"]])
    i = operator.post(
        url + "/import", json=dict(name="RemoteBroken", candidate=entries[0]["id"])
    ).json()
    jobs.tick("ingest")
    assert jobs.get_job(i)["phase"] == "failed"
    assert operator.get("/api/models?scope=mine&q=RemoteBroken").json()["total"] == 0


def test_source_cancel_and_stale(clients, operator):
    root = DATA / "sources" / "rotating"
    root.mkdir()
    for name, raw in sample.items():
        (root / name).write_bytes(raw)
    path = "/api/admin/locations"
    sid = operator.post(
        path, json=dict(label="Source", kind="local", path="rotating")
    ).json()["id"]
    url = path + "/" + sid
    choice = operator.get(url + "/models").json()[0]["id"]
    payload = dict(name="rotating", candidate=choice)
    job = operator.post(url + "/import", json=payload).json()
    assert operator.post("/api/jobs/" + job + "/cancel").is_success
    jobs.tick("ingest")
    assert jobs.get_job(job)["phase"] == "cancelled"
    assert not operator.get("/api/drafts").json()
    (root / "config.json").write_bytes(b"{}")
    assert operator.post(url + "/import", json=payload).status_code == 409
    assert operator.delete(url).is_success


def test_admin_nas_destination(clients, operator, tmp_path, monkeypatch):
    a, b, _ = clients
    nas = tmp_path / "remote"
    monkeypatch.setattr(fs, "nas", lambda: nas)
    monkeypatch.setenv("NAS_ROOT", str(nas))
    target = operator.post(
        "/api/admin/locations",
        json=dict(kind="upload_nas", label="NAS2", path="replica"),
    ).json()["id"]
    assert operator.put("/api/admin/default/" + target).is_success
    vid, i = draft(a, place="")
    jobs.tick("files")
    assert jobs.get_job(i)["phase"] == "done"
    with db() as c:
        v = version(c, vid, "alice")
    assert (
        nas / "uploads" / "replica" / vid / "model.safetensors"
    ).read_bytes() == weights
    assert (fs.prepare(v) / "model.safetensors").read_bytes() == weights
    assert b.get("/api/v/" + vid).status_code == 404


def test_preferences_per_user(clients):
    a, b, g = clients
    prefs = dict(locale="ja", theme="dark")
    assert g.put("/api/preferences", json=prefs).status_code == 401
    assert a.put("/api/preferences", json=prefs).json() == prefs
    assert (
        a.put("/api/preferences", json={"locale": "ja", "theme": "pink"}).status_code
        == 422
    )
    assert a.get("/api/me").json()["preferences"] == prefs
    assert b.get("/api/me").json()["preferences"] is None
    assert g.get("/api/me").json()["preferences"] is None


def test_probes(clients, monkeypatch):
    import httpx
    from hub import services

    guest = clients[-1]
    probe = app.state.probes[0]

    def fake(body):
        monkeypatch.setattr(jobs, "req", lambda *_: body)
        probe.poll()
        return guest.get("/api/services").json()[0]["state"]

    assert fake(dict(status="ok", heretic_available=True, active_jobs=1)) == "busy"
    assert fake(dict(status="ok", heretic_available=True, active_jobs=0)) == "ready"
    assert fake(dict(status="ok", heretic_available=False)) == "unavailable"

    def down(*_):
        raise httpx.ConnectTimeout("private host")

    monkeypatch.setattr(jobs, "req", down)
    probe.poll()
    result = guest.get("/api/services?refresh=true")
    assert result.json()[0]["state"] == "timeout" and "private" not in result.text
    probe.started = services.time.monotonic() - 10
    assert guest.get("/api/services").json()[0]["state"] == "timeout"
    assert guest.get("/api/me").is_success
    monkeypatch.setattr(jobs, "ENABLED", False)
    assert services.gpu("FORGE") == "disabled"
    assert services.hf() == "unconfigured"


def test_blocked_mount(monkeypatch):
    import threading

    gate = threading.Event()
    monkeypatch.setenv("NAS_ROOT", "/slow")
    monkeypatch.setattr(fs, "nas", lambda: gate.wait(10))
    try:
        with pytest.raises(TimeoutError):
            fs.bounded(fs.nas, 0.01)
    finally:
        gate.set()


def sync_index(operator, kind="local", path="auto"):
    from hub import catalog

    url = "/api/admin/locations"
    src = operator.post(
        url, json=dict(kind=kind, path=path, label="index-test")
    ).json()["id"]
    url += "/" + src
    catalog.refresh()
    return url, operator.get(url + "/index").json()


def test_catalog_lifecycle(clients, operator, monkeypatch, tmp_path):
    from hub import catalog
    import threading

    stop = threading.Event()
    root = DATA / "sources" / "auto"
    root.mkdir(parents=True)
    for n, raw in sample.items():
        (root / n).write_bytes(raw)
    url, entries = sync_index(operator)
    assert len(entries) == 1 and entries[0]["state"] == "pending"
    vid = entries[0]["id"]
    model = "/api/v/" + vid
    assert not (DATA / "objects" / vid).exists()
    parent = next(
        x
        for x in operator.get("/api/admin/locations").json()["sources"]
        if x["kind"] == "local" and not x["path"]
    )
    assert any(
        e["id"] == vid
        for e in operator.get("/api/admin/locations/" + parent["id"] + "/index").json()
    )
    assert operator.delete("/api/admin/locations/" + parent["id"]).is_success
    assert operator.get("/api/models?scope=mine").json()["total"] == 1
    assert not clients[0].get("/api/models").json()["total"]
    assert clients[0].get(model).status_code == 404
    assert clients[0].get(url + "/index").status_code == 403
    assert operator.get(model + "/download/0").status_code == 409
    assert operator.post(model + "/visibility?publish=true").status_code == 409
    assert (
        operator.post("/api/jobs", json=dict(kind="eval", vid=vid)).status_code == 409
    )
    assert operator.post("/api/admin/index/" + vid + "/scan").status_code == 202
    assert catalog.scan_one(stop)
    v = operator.get(model).json()
    assert v["source_state"] == "ready" and v["source_label"] == "index-test"
    assert operator.post(model + "/move?place=local").status_code == 409
    assert operator.post(model + "/restore?tag=copy").status_code == 409
    assert operator.delete(model).status_code == 409
    assert operator.put(model + "/metadata", json=card).is_success
    assert not (root / ".manifest.json").exists()
    assert operator.post(model + "/visibility?publish=true").is_success
    assert "source_label" not in clients[0].get(model).json()
    assert clients[0].get("/api/models").json()["items"][0]["source_label"] is None
    fileidx = next(
        i for i, f in enumerate(v["files"]) if f["path"] == "model.safetensors"
    )
    download = model + "/download/" + str(fileidx)
    assert clients[0].get(download).content == weights
    r = clients[0].get(download, headers={"Range": "bytes=3-9"})
    assert r.status_code == 206 and r.content == weights[3:10]
    assert (
        zipfile.ZipFile(io.BytesIO(operator.get(model + "/download/-1").content)).read(
            "config.json"
        )
        == sample["config.json"]
    )
    stage = tmp_path / "bridge"
    with db() as c:
        obj = version(c, vid, "siteadmin")
    catalog.stage(obj, stage)
    assert (stage / "model.safetensors").read_bytes() == weights

    def refresh():
        assert operator.post(url + "/refresh").is_success
        catalog.refresh()
        return operator.get(url + "/index").json()

    assert refresh()[0]["id"] == vid
    root.rename(root.with_name("hidden"))
    assert refresh()[0]["state"] == "offline"
    assert operator.get(model).json()["source_state"] == "offline"
    assert operator.get(download).status_code == 409
    root.with_name("hidden").rename(root)
    assert refresh()[0]["state"] == "ready"
    (root / "config.json").write_bytes(b'{"model_type":"bad!"}')
    assert operator.get(download).status_code == 409
    new = refresh()[0]
    assert new["id"] != vid and new["state"] == "pending" and not new["published"]
    assert clients[0].get(model).status_code == 404
    assert operator.get(model).json()["source_state"] == "replaced"
    assert operator.get("/api/models?scope=mine").json()["total"] == 1
    monkeypatch.setattr(
        fs, "clam", lambda *_: (_ for _ in ()).throw(fs.Invalid("blocked"))
    )
    operator.post("/api/admin/index/" + new["id"] + "/scan")
    assert catalog.scan_one(stop)
    assert operator.get(url + "/index").json()[0]["state"] == "blocked"
    assert operator.delete(url).is_success
    assert operator.get("/api/v/" + new["id"]).status_code == 404
    assert (root / "model.safetensors").read_bytes() == weights


def test_index_remote(clients, operator, monkeypatch):
    from hub import catalog, sources
    import threading

    def metadata(loc):
        return "a" * 40, {
            n: dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            for n, raw in sample.items()
        }

    monkeypatch.setattr(sources, "remote_files", metadata)
    fetched = []

    def chunks(src, commit, f):
        fetched.append(f["source"])
        assert commit == "a" * 40
        yield sample[f["source"]]

    monkeypatch.setattr(sources, "remote_chunks", chunks)
    url, items = sync_index(operator, "hf", "test/auto")
    assert len(items) == 1 and not fetched
    vid = items[0]["id"]
    assert operator.post("/api/admin/index/" + vid + "/scan").is_success
    catalog.scan_one(threading.Event())
    assert operator.get(url + "/index").json()[0]["state"] == "ready"
    assert (
        operator.get("/api/v/" + vid + "/download/0").content
        == sample[items[0]["files"][0]]
    )
    assert not (DATA / "objects" / vid).exists() and not list(
        (DATA / "pending").glob("source-*")
    )


@pytest.fixture()
def indexed_move(operator, tmp_path, monkeypatch):
    from hub import catalog, sources
    import threading

    monkeypatch.setattr(sources, "DATA", tmp_path)
    parent = tmp_path / "sources" / "relay"
    parent.mkdir(parents=True)
    for n, raw in sample.items():
        (parent / n).write_bytes(raw)
    (parent / "training.log").write_bytes(b"private")
    (jobs.WORK / "outputs").mkdir(parents=True)
    locs = operator.get("/api/admin/locations").json()["sources"]
    ids = {x["kind"]: x["id"] for x in locs}
    catalog.refresh()
    model = operator.get("/api/admin/locations/" + ids["local"] + "/index").json()[0]
    vid = model["id"]
    url = "/api/admin/index/" + vid
    assert (
        operator.post(url + "/move", json={"target": ids["forge"]}).status_code == 409
    )
    assert operator.post(url + "/scan").is_success
    assert catalog.scan_one(threading.Event())
    assert operator.get("/api/v/" + vid).json()["source_state"] == "ready"
    return ids, url, parent, vid


@pytest.mark.parametrize("remove", [True, False])
def test_relocate(indexed_move, clients, operator, remove):
    from hub import catalog

    ids, url, parent, vid = indexed_move
    target = ids["forge"]
    payload = dict(target=target, remove_original=remove)
    assert clients[0].get(url + "/destinations").status_code == 403
    assert clients[0].post(url + "/move", json=payload).status_code == 403
    assert (
        operator.post(url + "/move", json={"target": ids["local"]}).status_code == 422
    )
    dest = operator.get(url + "/destinations").json()
    assert dest["removable"] and dest["folder"] == "relay"
    assert not next(x for x in dest["targets"] if x["id"] == target)["reason"]
    model = "/api/v/" + vid
    assert operator.put(model + "/metadata", json=card).is_success
    assert operator.post(model + "/visibility?publish=true").is_success
    job = operator.post(url + "/move", json=payload)
    assert job.status_code == 202, job.text
    assert operator.post(url + "/move", json=payload).status_code == 409
    assert operator.delete("/api/admin/locations/" + target).status_code == 409
    assert (
        operator.post("/api/jobs", json=dict(kind="eval", vid=vid)).status_code == 409
    )
    jobs.tick("files")
    j = jobs.get_job(job.json())
    assert j["phase"] == "done", j
    assert j["result"]["retained"] == (not remove)
    catalog.refresh()
    assert operator.get("/api/admin/locations/" + ids["local"] + "/index").json() == []
    after = operator.get("/api/admin/locations/" + target + "/index").json()
    assert len(after) == 1 and after[0]["id"] == vid and after[0]["state"] == "ready"
    assert (parent / "training.log").is_file()
    for name, raw in sample.items():
        assert (parent / name).exists() != remove
        assert (jobs.WORK / "outputs" / "relay" / name).read_bytes() == raw
    v = clients[0].get(model).json()
    assert v["published"] and v["card"]["readme"] == card["readme"]
    assert (
        clients[0].get(model + "/download/0").content == sample[v["files"][0]["path"]]
    )
    assert operator.get("/api/models?scope=mine").json()["total"] == 1


def test_relocate_failure(indexed_move, operator, monkeypatch):
    from hub import relocation

    ids, url, parent, vid = indexed_move
    payload = dict(target=ids["forge"], remove_original=True)
    dest = jobs.WORK / "outputs" / "relay"
    dest.mkdir()
    assert operator.post(url + "/move", json=payload).status_code == 409
    dest.rmdir()
    real = relocation.writable
    monkeypatch.setattr(relocation, "writable", lambda p: p != parent and real(p))
    assert operator.post(url + "/move", json=payload).status_code == 409
    monkeypatch.setattr(relocation, "writable", real)
    job = operator.post(url + "/move", json=payload)
    monkeypatch.setattr(fs, "hashfile", lambda p: "wrong")
    jobs.tick("files")
    assert jobs.get_job(job.json())["phase"] == "failed"
    assert not list(dest.parent.iterdir())
    assert (parent / "model.safetensors").read_bytes() == weights
    assert operator.get("/api/v/" + vid).json()["source_state"] == "ready"


def test_relocate_shared(indexed_move, operator):
    from hub import catalog

    ids, url, parent, vid = indexed_move
    (parent / "other.gguf").write_bytes(b"retain")
    j = operator.post(
        url + "/move", json=dict(target=ids["forge"], remove_original=True)
    )
    jobs.tick("files")
    assert jobs.get_job(j.json())["phase"] == "done"
    catalog.refresh()
    assert not (parent / "model.safetensors").exists()
    assert (parent / "config.json").read_bytes() == sample["config.json"]
    assert (parent / "other.gguf").read_bytes() == b"retain"


def test_relocate_nested(indexed_move, operator):
    from hub import catalog

    ids, url, parent, vid = indexed_move
    child = operator.post(
        "/api/admin/locations",
        json=dict(label="archive", kind="local", path="storage/new"),
    ).json()["id"]
    j = operator.post(url + "/move", json=dict(target=child, remove_original=False))
    jobs.tick("files")
    assert jobs.get_job(j.json())["phase"] == "done"
    catalog.refresh()
    assert operator.get("/api/admin/locations/" + ids["local"] + "/index").json() == []
    assert (
        operator.get("/api/admin/locations/" + child + "/index").json()[0]["id"] == vid
    )
    assert (parent / "model.safetensors").is_file()
    assert (
        parent.parent / "storage" / "new" / "relay" / "model.safetensors"
    ).read_bytes() == weights
    (parent / "config.json").write_bytes(b'{"model_type":"updated"}')
    operator.post("/api/admin/locations/" + ids["local"] + "/refresh")
    catalog.refresh()
    assert operator.get("/api/models?scope=mine").json()["total"] == 2


def test_relocate_after_change(indexed_move, operator):
    ids, url, parent, vid = indexed_move
    j = operator.post(
        url + "/move", json=dict(target=ids["forge"], remove_original=True)
    )
    (parent / "config.json").write_bytes(b'{"model_type":"updated"}')
    jobs.tick("files")
    assert jobs.get_job(j.json())["phase"] == "failed"
    assert not list((jobs.WORK / "outputs").iterdir())
    assert (parent / "model.safetensors").is_file()


def test_source_connection_errors(operator, monkeypatch):
    from hub import catalog, sources

    url = "/api/admin/locations"
    local = operator.post(
        url, json=dict(kind="local", path="app/model", label="NAS")
    ).json()["id"]
    nas = operator.post(url, json=dict(kind="nas", label="Remote")).json()["id"]
    catalog.refresh()

    def errors():
        return {
            x["id"]: x["error"]
            for x in operator.get(url).json()["sources"]
            if x["state"] == "offline"
        }

    assert errors()[local] == "來源目錄尚未建立或未掛載"
    assert errors()[nas] == "NAS 尚未設定"

    def denied(_):
        raise PermissionError("private path")

    monkeypatch.setattr(sources, "discover", denied)
    operator.post(f"{url}/{nas}/refresh")
    catalog.refresh()
    assert errors()[nas] == "沒有權限讀取來源目錄"


def test_relocate_nas_timestamps(indexed_move, operator, monkeypatch, tmp_path):
    from hub import catalog, relocation

    ids, url, parent, vid = indexed_move
    root = tmp_path / "remote"
    (root / "sources").mkdir(parents=True)
    monkeypatch.setattr(fs, "nas", lambda: root)
    target = operator.post(
        "/api/admin/locations", json=dict(kind="nas", label="NAS")
    ).json()["id"]
    reserve = relocation.reserve_and_rename

    def rename(src, dest):
        reserve(src, dest)
        # SMB may replace cached local times with server times on rename.
        os.utime(dest / "config.json", (1700000000, 1700000000))

    monkeypatch.setattr(relocation, "reserve_and_rename", rename)
    job = operator.post(url + "/move", json=dict(target=target, remove_original=False))
    assert job.status_code == 202
    jobs.tick("files")
    assert jobs.get_job(job.json())["phase"] == "done"
    catalog.refresh()
    items = operator.get("/api/admin/locations/" + target + "/index").json()
    assert [(x["id"], x["state"]) for x in items] == [(vid, "ready")]
    assert (parent / "model.safetensors").read_bytes() == weights


def test_nas_failed_verification(indexed_move, operator, monkeypatch, tmp_path):
    _, url, parent, vid = indexed_move
    root = tmp_path / "remote"
    (root / "sources").mkdir(parents=True)
    monkeypatch.setattr(fs, "nas", lambda: root)
    target = operator.post(
        "/api/admin/locations", json=dict(kind="nas", label="NAS")
    ).json()["id"]
    job = operator.post(url + "/move", json=dict(target=target, remove_original=True))
    monkeypatch.setattr(fs, "hashfile", lambda p: "wrong")
    jobs.tick("files")
    assert jobs.get_job(job.json())["phase"] == "failed"
    assert not list((root / "sources").iterdir())
    assert (parent / "model.safetensors").read_bytes() == weights
    assert operator.get("/api/v/" + vid).json()["source_state"] == "ready"


@pytest.fixture
def ollama_server(monkeypatch):
    import httpx
    from hub import ollama

    server = dict(
        tags=[dict(name="alpha:latest", digest="id", size=42)], loaded=[], calls=[]
    )

    def req(service, path):
        assert service == "OLLAMA"
        return {"models": server[{"/api/tags": "tags", "/api/ps": "loaded"}[path]]}

    def handler(request):
        import json

        server["calls"].append((request.method, request.url.path, request.content))
        path = request.url.path
        if request.method == "HEAD":
            return httpx.Response(404)
        if path in ("/api/create", "/api/pull"):
            payload = json.loads(request.content)
            server["tags"].append(dict(name=payload["model"], digest="new"))
            return httpx.Response(
                200, text='{"total":12,"completed":6}\n{"status":"success"}\n'
            )
        return httpx.Response(200, json={"done": True})

    real = httpx.Client
    monkeypatch.setattr(jobs, "req", req)
    monkeypatch.setattr(
        ollama.httpx,
        "Client",
        lambda **kw: real(**kw, transport=httpx.MockTransport(handler)),
    )
    return server


def test_ollama_management(operator, clients, ollama_server):
    from hub import ollama
    import json

    api = "/api/admin/ollama"
    s = ollama_server
    tag = s["tags"][0]
    assert clients[0].get(api).status_code == 403
    assert (
        clients[0]
        .post(api, json=dict(action="delete", model=tag["name"], digest=tag["digest"]))
        .status_code
        == 403
    )
    assert operator.get(api).json()[0]["size"] == 42

    def execute(action, ok=True, **extra):
        res = operator.post(
            api,
            json={
                "model": tag["name"],
                "digest": tag["digest"],
                "action": action,
                **extra,
            },
        )
        assert res.status_code == 202
        ollama.tick()
        j = jobs.get_job(res.json())
        assert j["phase"] == ("done" if ok else "failed"), j
        return j

    execute("delete", False, digest="stale")
    execute("copy", False, destination="library/alpha")
    assert not s["calls"]
    execute("load")
    assert json.loads(s["calls"][-1][2])["keep_alive"] == "5m"
    s["loaded"] = [dict(**tag, size_vram=30)]
    assert operator.get(api).json()[0]["vram"] == 30
    execute("delete", False)
    execute("unload")
    assert json.loads(s["calls"][-1][2])["keep_alive"] == 0
    s["loaded"] = []
    execute("copy", destination="alpha:two")
    assert s["calls"][-1][:2] == ("POST", "/api/copy")
    execute("delete")
    assert s["calls"][-1][:2] == ("DELETE", "/api/delete")
    assert execute("pull", model="qwen3:8b")["result"]["total"] == 12
    for name in [
        "https://bad/path",
        "../tag",
        "custom.host/owner/tag",
        "library/mh-test",
    ]:
        assert operator.post(api, json=dict(action="pull", model=name)).status_code in (
            409,
            422,
        )
    pending = operator.post(api, json=dict(action="pull", model="another")).json()
    assert operator.post("/api/jobs/" + pending + "/cancel").is_success
    assert jobs.get_job(pending)["phase"] == "cancelled"


def test_ollama_unavailable(operator, monkeypatch):
    import httpx

    def down(*args):
        raise httpx.ConnectTimeout("internal host")

    monkeypatch.setattr(jobs, "req", down)
    r = operator.get("/api/admin/ollama")
    assert r.status_code == 503 and "internal" not in r.text


def test_ollama_gguf_import(operator, clients, ollama_server, tmp_path, monkeypatch):
    from hub import catalog, ollama, sources
    import threading
    from gguf import GGUFWriter

    monkeypatch.setattr(sources, "DATA", tmp_path)
    folder = tmp_path / "sources" / "ollama"
    folder.mkdir(parents=True)
    path = folder / "tiny.gguf"
    writer = GGUFWriter(path, "llama")
    writer.add_tensor("token_embd.weight", np.ones((32, 16), dtype=np.float32))
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()
    url, items = sync_index(operator, path="ollama")
    vid = items[0]["id"]
    payload = dict(kind="import", vid=vid)
    assert operator.post("/api/jobs", json=payload).status_code == 409
    assert catalog.scan_one(threading.Event())
    assert clients[0].post("/api/jobs", json=payload).status_code == 404
    job = operator.post("/api/jobs", json=payload)
    assert job.status_code == 202
    assert operator.post("/api/jobs", json=payload).status_code == 409
    ollama.tick()
    jobs.tick("files")
    assert jobs.get_job(job.json())["phase"] == "done"
    assert ollama_server["calls"][1][2] == path.read_bytes()
    detail = "/api/v/" + vid
    assert operator.get(detail).json()["chat"]
    api = "/api/admin/ollama"
    linked = next(x for x in operator.get(api).json() if x["linked"])
    assert linked["linked"] == vid
    removal = dict(action="delete", model=linked["name"], digest=linked["digest"])
    chat = operator.post(
        "/api/jobs", json=dict(kind="chat", vid=vid, prompt="hello")
    ).json()
    blocked = operator.post(api, json=removal).json()
    ollama.tick()
    assert jobs.get_job(blocked)["phase"] == "failed"
    assert operator.post("/api/jobs/" + chat + "/cancel").is_success
    deletion = operator.post(api, json=removal).json()
    ollama.tick()
    assert jobs.get_job(deletion)["phase"] == "done"
    assert not operator.get(detail).json()["chat"] and path.exists()


def test_gpu_advanced_training(clients):
    a, b, guest = clients
    vid = upload(a)
    fields = a.get("/api/job-options").json()["fields"]
    assert {k: len(v) for k, v in fields.items()} == dict(
        train=31, process=59, generate=17, build=5, merge=2, eval=11, **{"import": 6}
    )
    assert guest.get("/api/job-options").status_code == 401
    opts = dict(
        dataset="lab/rows",
        dataset_config="config-a",
        dataset_format="text",
        text_field="story",
        max_steps=0,
        num_train_epochs=2.5,
        learning_rate=0.02,
        batch_size=2,
        max_seq_length=65536,
        lora_alpha=42,
        target_modules=["q_proj", "k_proj", "q_proj"],
        optim="adamw_torch",
        packing=True,
        output_name="lab",
    )

    def post(kind="train", **kw):
        return a.post("/api/jobs", json=dict(kind=kind, vid=vid, advanced=kw))

    job = jobs.get_job(post(**opts).json())
    with db() as c:
        v = version(c, vid, "alice")
    jobs.paths(job, v)
    sent = jobs.payload(job, v)
    assert (
        sent["target_modules"] == ["q_proj", "k_proj"]
        and not sent["assistant_only_loss"]
    )
    assert (
        sent["output_name"] == "mh-" + job["id"] + "-lab"
        and sent["max_steps"] == 0
        and sent["num_train_epochs"] == 2.5
    )
    assert sent["dataset"] == "lab/rows" and sent["max_seq_length"] == 65536
    for invalid in [
        dict(learning_rate=0),
        dict(max_steps=-1),
        dict(target_modules=["x/y"]),
        dict(model="/tmp"),
        dict(dataset="../another"),
        dict(output_name="../data"),
        dict(hf_token=secrets.token_urlsafe(24)),
        dict(batch_size=True),
        dict(optim="other"),
    ]:
        assert post(**{**opts, **invalid}).status_code == 422
    assert b.get("/api/merge-bases").json() == []
    assert a.get("/api/merge-bases").json()[0]["id"] == vid
    for invalid in [
        dict(n_trials=1, n_startup_trials=2),
        dict(low_vram_moe=True),
        dict(heretic_channel="ara", quantization="bnb_4bit"),
        dict(good_eval_split="train[2:5]"),
        dict(modifier="ara", seed_trials=[dict(neighbor_count=1.5)]),
        dict(seed_source="abcdef012345"),
        dict(reexport_source="abcdef012345"),
    ]:
        assert post("process", **invalid).status_code == 422
    assert post("process", trust_remote_code=True).status_code == 403
    j = jobs.get_job(
        post(
            "process",
            n_trials=2,
            export_strategy="adapter",
            low_vram_moe=True,
            seed_trials=[dict(direction_index=2)],
        ).json()
    )
    assert j["params"]["export"] == "adapter"
    body = jobs.payload(j, v)
    assert body["n_trials"] == body["n_startup_trials"] == 2
    assert body["low_vram_moe"] and body["seed_trials"] == [dict(direction_index=2)]
    assert post("import", import_format="gguf", quantize="int4").status_code == 422
    j = jobs.get_job(
        post(
            "import",
            import_format="gguf",
            quantize="q4_K_M",
            include_mtp=True,
            modelfile="FROM .",
        ).json()
    )
    assert jobs.payload(j, v)["include_mtp"]
    assert post("eval", backend="ollama").status_code == 422
    j = jobs.get_job(
        post("eval", tasks="gsm8k,hellaswag,gsm8k", limit=None, log_samples=True).json()
    )
    body = jobs.payload(j, v)
    assert (
        body["tasks"] == "gsm8k,hellaswag"
        and body["limit"] is None
        and body["log_samples"]
    )


def test_gpu_dataset_formats(clients):
    import json

    a, b, _ = clients
    texts = json.loads(data)
    for fmt, row in [
        ("messages", texts),
        ("text", {"story": "a"}),
        ("sharegpt", {"conversations": [{"from": "human", "value": "hi"}]}),
        ("messages_json", {"messages_json": json.dumps(texts["messages"])}),
        ("fable_trace", {"row_json": json.dumps(texts)}),
        ("prompt_completion", {"prompt": "hi", "completion": "hi"}),
    ]:
        target = "/api/datasets?title=private&fmt=" + fmt + "&text_field=story"
        assert a.post(target, content=b"{}").status_code == 422
        r = a.post(target, content=json.dumps(row))
        assert r.is_success, r.text
        assert b.get("/api/datasets/" + r.json()).status_code == 404
    assert {x["format"] for x in a.get("/api/datasets").json()} == set(
        jobs.parameters.DATA_FORMATS
    )
    assert b.get("/api/datasets").json() == []


def test_advanced_generation(operator, monkeypatch):
    from hub import parameters

    monkeypatch.setattr(parameters, "OPENAI_URL", "http://test.invalid:7777")
    service_key = secrets.token_urlsafe(24)
    monkeypatch.setattr(parameters, "OPENAI_KEY", service_key)
    vid = upload(operator)
    opts = dict(
        api="openai",
        ollama_model="test-model",
        dataset="org/dataset",
        split="test",
        samples=200000,
        parallel=5,
        min_think_chars=12,
        max_think_chars=0,
        output_name="sample",
    )
    post = lambda kind, settings, **rest: operator.post(
        "/api/jobs", json=dict(kind=kind, vid=vid, advanced=settings, **rest)
    )
    assert (
        post("generate", dict(opts, api_key=secrets.token_urlsafe(24))).status_code
        == 422
    )
    assert post("generate", dict(opts, ollama_url="http://unused")).status_code == 422
    job = jobs.get_job(post("generate", opts).json())
    with db() as c:
        v = version(c, vid, "siteadmin")
    calls = []

    def mock(service, path, body):
        calls.append(body)
        return dict(id="remote")

    monkeypatch.setattr(jobs, "req", mock)
    jobs.launch(job, v)
    assert (
        calls[0]["api_key"] == service_key
        and calls[0]["ollama_url"] == parameters.OPENAI_URL
    )
    assert service_key not in operator.get("/api/jobs").text
    jobs.update(job["id"], phase="done")
    b = jobs.get_job(
        post(
            "build",
            dict(only_with_think=True, min_think_chars=9, max_think_chars=0),
            source=job["id"],
        ).json()
    )
    body = jobs.payload(b, v)
    assert (
        body["split"] == "test"
        and body["dataset"] == "org/dataset"
        and body["only_with_think"]
    )
    assert body["output_name"] == calls[0]["output_name"]


def test_heretic_reexport(clients, monkeypatch):
    a, b, _ = clients
    vid = upload(a)
    i = a.post(
        "/api/jobs",
        json=dict(vid=vid, kind="process", advanced=dict(output_name="example")),
    ).json()
    jobs.update(i, upstream="a" * 12, phase="done")
    url = "/api/jobs/" + i

    def mock(service, path, body=None):
        if path.endswith("/trials"):
            return dict(exportable=True, front=[dict(front_index=0, trial=5, kl=0.25)])
        assert path == "/api/jobs/" + ("a" * 12) + "/reexport" and body == dict(
            front_indices=[0]
        )
        return dict(jobs=[dict(id="b" * 12, request=dict(reexport_trial_number=5))])

    monkeypatch.setattr(jobs, "req", mock)
    assert b.get(url + "/trials").status_code == 404
    assert a.get(url + "/trials").json()[0]["trial"] == 5
    assert a.post(url + "/reexport", json=dict(front_indices=[1])).status_code == 422
    result = a.post(url + "/reexport", json=dict(front_indices=[0]))
    j = jobs.get_job(result.json()[0])
    assert jobs.parameters.output_name(j) == f"mh-{i}-example-aaaaaa-t5"
    with db() as c:
        jobs.launch(j, version(c, vid, "alice"))
    assert jobs.get_job(j["id"])["upstream"] == "b" * 12


def test_advanced_merge_unlinked_adapter(clients, operator, monkeypatch, tmp_path):
    import threading
    from hub import catalog, sources

    monkeypatch.setattr(sources, "DATA", tmp_path)
    folder = tmp_path / "sources" / "unbound"
    folder.mkdir(parents=True)
    (folder / "adapter_config.json").write_bytes(b'{"peft_type":"LORA"}')
    (folder / "adapter_model.safetensors").write_bytes(weights)
    base = upload(operator)
    assert clients[0].get("/api/merge-bases").json() == []
    choices = operator.get("/api/merge-bases").json()
    assert [x["id"] for x in choices if x["state"] == "ready"] == [base]
    _, items = sync_index(operator, path="unbound")
    vid = items[0]["id"]
    payload = dict(kind="merge", vid=vid, base=base, advanced=dict(lora_alpha=7.5))
    assert operator.post("/api/jobs", json=payload).status_code == 409
    assert catalog.scan_one(threading.Event())
    assert operator.post("/api/jobs", json=payload).status_code == 422
    payload["bind_base"] = True
    r = operator.post("/api/jobs", json=payload)
    assert r.status_code == 202, r.text
    j = jobs.get_job(r.json())
    with db() as c:
        v = version(c, vid, "siteadmin")
    assert v["card"]["base"] == base
    jobs.paths(j, v)
    body = jobs.payload(j, v)
    assert body["lora_alpha"] == 7.5 and body["base_output"] == "mh-" + base


def test_project_name(clients, admin_password):
    _, _, guest = clients
    assert app.title == "NeuralForge"
    response = guest.post(
        "/api/auth/register",
        json={"name": "neuralforge", "password": admin_password},
    )
    assert response.status_code == 409
