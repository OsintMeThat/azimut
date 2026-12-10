"""OSA documents and packages for the import tests (`engine/osaimport.py`).

Built here rather than copied from the OSA repository, so each test states exactly the
fields it is about.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import zipfile
from typing import Any

from PIL import Image

SCHEMA_05 = "https://open-geolocation.org/osa/schemas/0.5.0/document.schema.json"
SCHEMA_06 = "https://open-geolocation.org/osa/schemas/0.6.0/document.schema.json"
EVENT = "4f1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f70"
SOURCE = "9b2d7e1a-3c4f-4a5b-8c6d-7e8f9a0b1c2d"


def png(color=(120, 60, 30), size=(80, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def upload(client, cid, data: bytes, name="photo.png", mime="image/png", source_url="") -> dict[str, Any]:
    form = {"source_url": source_url} if source_url else None
    res = client.post(f"/api/cases/{cid}/media/upload", files={"file": (name, io.BytesIO(data), mime)}, data=form)
    assert res.status_code == 200, res.text
    return res.json()


def source(*, digest: str = "", mime: str = "image/png", links=(), filename="", ident=SOURCE, **more) -> dict[str, Any]:
    out: dict[str, Any] = {"id": ident}
    if digest:
        out["media"] = {"sha256": digest, "mime": mime, **({"filename": filename} if filename else {})}
    if links:
        out["links"] = [{"url": url} for url in links]
    out.update(more)
    return out


def event(**over) -> dict[str, Any]:
    """The canonical geolocation: a place, a camera, a landmark, a candidate, a picture."""
    base: dict[str, Any] = {
        "id": EVENT,
        "title": "Strike on a depot north of the river",
        "location": {"lat": 48.5123, "lng": 35.0456, "radius_m": 50, "confidence": "certain", "x:method": "match"},
        "time": [
            {"value": "2026-03-14", "confidence": "probable"},
            {"value": "2026-03-14T08:30:00Z", "role": "observed", "source": SOURCE},
        ],
        "sources": [{"id": SOURCE, "role": "direct", "x:note": "kept"}],
        "authors": [{"name": "analyst_a", "url": "https://platform.example/u/analyst_a"}],
        "updated_at": "2026-11-05T09:58:00Z",
        "proof": {
            "text": "The water tower and the rail spur match.",
            "points": [
                {"lat": 48.5101, "lng": 35.0402, "role": "camera", "source": SOURCE},
                {"lat": 48.513, "lng": 35.047, "role": "landmark", "label": "Water tower"},
                {"lat": 48.6, "lng": 35.1, "role": "candidate"},
            ],
        },
        "origin": {"tool": "example", "url": "https://platform.example/events/1842"},
        "x:review": {"state": "checked"},
    }
    for key, value in over.items():
        if value is None:
            base.pop(key, None)
        else:
            base[key] = value
    return base


def document(events, sources, schema=SCHEMA_05, **more) -> dict[str, Any]:
    return {
        "$schema": schema,
        "producer": {"tool": "example", "version": "1.4.0"},
        "created_at": "2026-11-05T10:00:00Z",
        "events": copy.deepcopy(list(events)),
        "sources": copy.deepcopy(list(sources)),
        **more,
    }


def package(doc: dict[str, Any], files: dict[str, bytes], extra: dict[str, bytes] | None = None) -> bytes:
    """A `.osa.zip`: the document and each file at `files/<name>`."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("document.osa.json", json.dumps(doc))
        for name, data in files.items():
            archive.writestr(f"files/{name}", data)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buf.getvalue()


def stage(client, cid, doc: dict[str, Any]):
    res = client.post(f"/api/cases/{cid}/osa-imports", json=doc)
    assert res.status_code == 200, res.text
    return res.json()["token"], res.json()["preview"]


def stage_file(client, cid, data: bytes, name="feed.osa.zip"):
    return client.post(
        f"/api/cases/{cid}/osa-imports", files={"file": (name, io.BytesIO(data), "application/octet-stream")}
    )


def commit(client, cid, token, ids):
    res = client.post(f"/api/cases/{cid}/osa-imports/{token}/commit", json={"events": list(ids)})
    assert res.status_code == 200, res.text
    return res.json()


def bring(client, cid, doc, ids=None):
    """Stage a document and land every event it holds, or those asked for."""
    token, preview = stage(client, cid, doc)
    return commit(client, cid, token, ids if ids is not None else [row["id"] for row in preview["events"]])


def scenes_of(client, cid, path) -> list[dict[str, Any]]:
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    return (work or {}).get("spec", {}).get("scenes") or []


def scene_of(client, cid, path, event_id=EVENT) -> dict[str, Any]:
    return next(s for s in scenes_of(client, cid, path) if any(r.get("id") == event_id for r in s.get("osa") or []))
