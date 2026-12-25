"""Somebody at work on a case for as long as asked, at random and through the app's own routes.

What a route refuses is skipped: people try things too. What a route breaks on is not.
"""

from __future__ import annotations

import base64
import random
from collections.abc import Callable
from typing import Any

import fullcase
from analysts import Analyst

#: Few names and few pictures, so that two people often choose the same.
NAMES = ("Quay", "Pier", "Marigold", "Untitled", "Proof 3", "Radko Vescar")
FOLDERS = ("North", "South", "North/Docks")
KINDS = ("place", "vessel", "person", "organization", "bookmark", "account", "claim")
VERBS = ("related-to", "part-of", "located-at", "based-at", "about", "at", "member-of", "same-image-as", "posted")
LINES = ("Seen at dusk.", "Two masts.", "Not the same hull.", "A crane behind it.", "Checked twice.")


class Hands:
    def __init__(self, who: Analyst, rng: random.Random) -> None:
        self.who, self.rng, self.done = who, rng, 0
        self.acts: list[Callable[[], Any]] = [
            getattr(self, name) for name in sorted(dir(type(self))) if name.startswith("act_")
        ]

    def work(self, times: int) -> list[str]:
        """What was done, for whoever has to understand a seed."""
        said = []
        for _ in range(times):
            act = self.rng.choice(self.acts)
            self.refused = "nothing to do it to"
            said.append(f"{self.who.name}: {act.__name__[4:]}" + ("" if act() else f" ({self.refused})"))
        self.who.rests()
        return said

    # -- finding something to work on ----------------------------------------------------------

    def ask(self, method: str, path: str, **more: Any) -> Any:
        answer = self.who.client.request(method, f"/api/cases/{self.who.id}/{path}".rstrip("/"), **more)
        assert answer.status_code < 500, (method, path, more, answer.text)
        if answer.status_code >= 300:
            self.refused = f"{method} {path}: {answer.text[:200]}"
            return None
        return answer.json()

    def one(self, *types: str) -> dict[str, Any] | None:
        held = [one for one in self.who.case.list_entities() if not types or one["type"] in types]
        return self.rng.choice(sorted(held, key=lambda one: one["id"])) if held else None

    def tie(self) -> dict[str, Any] | None:
        held = sorted(self.who.case.list_links(), key=lambda one: one["id"])
        return self.rng.choice(held) if held else None

    def colour(self) -> tuple[int, int, int]:
        return self.rng.choice(((200, 30, 30), (30, 200, 30), (30, 30, 200), (90, 90, 90)))

    def picture(self) -> str:
        found = self.one("media", "capture")
        return str(found["attrs"]["path"]) if found else ""

    # -- things and relations ----------------------------------------------------------------------

    def act_add(self) -> Any:
        attrs = {"lat": self.rng.randint(1, 4), "lon": 2.0} if (kind := self.rng.choice(KINDS)) == "place" else {}
        return self.ask(
            "POST", "entities", json={"type": kind, "label": self.rng.choice(NAMES), "attrs": attrs}
        )

    def act_name(self) -> Any:
        found = self.one()
        return found and self.ask(
            "PATCH", f"entities/{found['id']}", json={"label": self.rng.choice(NAMES)}
        )

    act_name_again = act_name

    def act_say(self) -> Any:
        found = self.one()
        attrs: dict[str, Any] = self.rng.choice(
            (
                {"notes": self.rng.choice(LINES)},
                {"notes": ""},
                {"folder": self.rng.choice(FOLDERS)},
                {"when": f"2026-0{self.rng.randint(1, 9)}-02"},
                {"country": self.rng.choice(("fr", "de"))},
            )
        )
        return found and self.ask("PATCH", f"entities/{found['id']}", json={"attrs": attrs})

    act_say_again = act_say

    def act_move(self) -> Any:
        found = self.one("place")
        where = {"lat": self.rng.randint(1, 4), "lon": self.rng.randint(1, 4)}
        return found and self.ask("PATCH", f"entities/{found['id']}", json={"attrs": where})

    def act_drop(self) -> Any:
        found = self.one()
        return found and self.ask("DELETE", f"entities/{found['id']}")

    act_drop_again = act_drop

    def act_restore(self) -> Any:
        held = (self.ask("GET", "trash") or {}).get("groups") or []
        return held and self.ask("POST", f"trash/{self.rng.choice(held)['id']}/restore")

    def act_tie(self) -> Any:
        one, other = self.one(), self.one()
        said = {"type": self.rng.choice(VERBS), "confidence": self.rng.choice((None, 1, 2, 3))}
        return one and other and self.ask(
            "POST", "links", json={"from_id": one["id"], "to_id": other["id"], **said}
        )

    act_tie_again = act_tie

    def act_answer(self) -> Any:
        found = self.tie()
        said = self.rng.choice(({"status": "confirmed"}, {"confidence": 2}, {"confidence": 3}))
        return found and self.ask("PATCH", f"links/{found['id']}", json=said)

    def act_untie(self) -> Any:
        found = self.tie()
        return found and self.ask("DELETE", f"links/{found['id']}")

    def act_merge(self) -> Any:
        one = self.one("place", "vessel", "person", "organization", "account")
        other = one and self.one(one["type"])
        return one and other and self.ask("POST", f"entities/{one['id']}/merge", json={"other": other["id"]})

    def act_state(self) -> Any:
        about, other = self.one("organization", "person", "vessel"), self.one("place")
        if about is None or other is None:
            return None
        said = {"states": self.rng.choice(("based-at", "seen-at")), "at": [other["id"]], "when": "2026-03-02"}
        return self.ask("POST", "timeline/claims", json={"statement": "", "about": [about["id"]], **said})

    # -- files -------------------------------------------------------------------------------------

    def act_upload(self) -> Any:
        size = (self.rng.choice((30, 40, 50)), 30)
        name = f"{self.rng.choice(('photo', 'quay', 'late'))}.png"
        file = {"file": (name, fullcase._png(size, self.colour()), "image/png")}
        return self.ask("POST", "media/upload", files=file)

    act_upload_again = act_upload

    def act_show(self) -> Any:
        one, photo = self.one("place", "vessel", "person"), self.one("media")
        return one and photo and self.ask(
            "POST", f"entities/{one['id']}/images", json={"media_ids": [photo["id"]]}
        )

    def act_hide(self) -> Any:
        one = self.one("place", "vessel", "person")
        held = one and (self.ask("GET", f"entities/{one['id']}/images") or {}).get("images")
        return one and held and self.ask(
            "DELETE", f"entities/{one['id']}/images/{self.rng.choice(held)['id']}"
        )

    def act_prove(self) -> Any:
        if not (src := self.picture()):
            return None
        shapes = [{"id": "s1", "kind": "rect", "x": self.rng.randint(1, 9), "y": 1, "w": 5, "h": 5}]
        spec = {"panels": [{"id": "p0", "src": src, "natural": [80, 60]}], "shapes": shapes}
        png = base64.b64encode(fullcase._png((90, 60), self.colour())).decode()
        title = self.rng.choice(NAMES)
        return self.ask("POST", "proofs", json={"title": title, "png_base64": png, "spec": spec})

    # -- what is written ---------------------------------------------------------------------------

    def act_note(self) -> Any:
        lines = [self.rng.choice(LINES) for _ in range(4)]
        return self.ask("POST", "notes", json={"title": self.rng.choice(NAMES), "content": "\n\n".join(lines)})

    def act_write(self) -> Any:
        found = self.one("note")
        if found is None:
            return None
        parts = (self.ask("GET", f"notes/{found['id']}") or {"text": ""})["text"].split("\n\n")
        at, other = self.rng.randrange(len(parts)), self.one()
        said = self.rng.choice(
            (
                self.rng.choice(LINES),
                f"[[entity:{other['id']}|{other['label']}]] again." if other else "Nobody.",
                f"![seen](/files/{self.who.id}/{self.picture()})",
            )
        )
        match self.rng.randrange(3):
            case 0:
                parts[at] = said
            case 1:
                parts.insert(at, said)
            case 2:
                del parts[at]
        return self.ask("PUT", f"notes/{found['id']}", json={"text": "\n\n".join(parts)})

    act_write_again = act_write

    def act_case_notes(self) -> Any:
        text = (self.ask("GET", "notes") or {}).get("text") or ""
        return self.ask("PUT", "notes", json={"text": f"{text}\n{self.rng.choice(LINES)}\n"})

    def act_table(self) -> Any:
        rows = [[self.rng.choice(LINES), ""] for _ in range(3)]
        return self.ask(
            "POST", "sheets", json={"title": self.rng.choice(NAMES), "columns": ["What", "So"], "rows": rows}
        )

    def act_cell(self) -> Any:
        found = self.one("sheet")
        held = found and self.ask("GET", f"sheets/{found['id']}")
        if not found or not held or not held["rows"]:
            return None
        rows = [list(row) for row in held["rows"]]
        match self.rng.randrange(3):
            case 0:
                row = self.rng.choice(rows)
                row[self.rng.randrange(len(row))] = self.rng.choice(LINES)
            case 1:
                rows.insert(self.rng.randrange(len(rows) + 1), [self.rng.choice(LINES)] * len(held["columns"]))
            case 2:
                del rows[self.rng.randrange(len(rows))]
        said = {"columns": held["columns"], "rows": rows, "meta": held["meta"], "stamp": held["stamp"]}
        return self.ask("PUT", f"sheets/{found['id']}", json=said)

    # -- compositions two people can work in at once -----------------------------------------------------

    def act_wall(self) -> Any:
        found = self.one("wall")
        name = str(found["attrs"]["spec"]).rsplit("/", 1)[-1].removesuffix(".json") if found else ""
        held = (name and self.ask("GET", f"walls/{name}")) or {"title": self.rng.choice(NAMES), "revision": None, "spec": {}}
        spec = held["spec"] or {"view": "people", "people": {"cards": {}, "free": [], "lines": []}}
        cards = spec["people"]["cards"]
        if cards and self.rng.random() < 0.3:
            del cards[self.rng.choice(sorted(cards))]
        elif card := self.one("person", "vessel", "place", "media"):
            cards[card["id"]] = {"x": self.rng.randint(0, 9) * 100, "y": 40}
        said = {"title": held["title"], "spec": spec, **({"name": name, "revision": held["revision"]} if name else {})}
        return self.ask("POST", "walls", json=said)

    def act_layer(self) -> Any:
        found = next(
            (one for one in self.who.case.list_entities() if one["type"] == "map-layer"), None
        ) if self.rng.random() < 0.8 else None
        if found is None:
            return self.ask("POST", "map-layers/editable", json={"title": self.rng.choice(NAMES)})
        name = str(found["attrs"]["spec"]).rsplit("/", 1)[-1].removesuffix(".json")
        held = self.ask("GET", f"map-layers/{name}/edit") or {}
        marks = [one["properties"]["key"] for one in (held.get("geojson") or {}).get("features", [])
                 if "key" in (one.get("properties") or {})]  # fmt: skip
        if marks and self.rng.random() < 0.6:
            key = self.rng.choice(sorted(marks))
            if self.rng.random() < 0.3:
                return self.ask("DELETE", f"map-layers/{name}/markers/{key}")
            return self.ask("PATCH", f"map-layers/{name}/markers/{key}", json={"name": self.rng.choice(NAMES)})
        where = {"lat": 48.0 + self.rng.randint(1, 9) / 10, "lon": 2.0}
        return self.ask("POST", f"map-layers/{name}/markers", json={**where, "name": self.rng.choice(NAMES)})

    # -- the case itself -----------------------------------------------------------------------------

    def act_folder(self) -> Any:
        match self.rng.randrange(3):
            case 0:
                return self.ask("POST", "folders", json={"name": self.rng.choice(FOLDERS)})
            case 1:
                names = {"source": self.rng.choice(FOLDERS), "target": self.rng.choice(("East", "West"))}
                return self.ask("POST", "folders/rename", json=names)
            case _:
                return self.ask("DELETE", "folders", params={"name": self.rng.choice(FOLDERS)})

    def act_pin(self) -> Any:
        found = self.one("person", "place", "vessel")
        spot = {"x": float(self.rng.randint(0, 9)), "y": 1.0}
        return found and self.ask(
            "PUT", "graph/pins", json={"lens": "all", "pins": [{"id": found["id"], **spot}]}
        )

    def act_task(self) -> Any:
        held = self.ask("GET", "todos") or {}
        lists = held.get("lists") or [{"id": "all", "name": "Tasks", "tasks": []}]
        tasks = lists[0]["tasks"]
        if tasks and self.rng.random() < 0.5:
            task = self.rng.choice(tasks)
            if self.rng.random() < 0.3:
                tasks.remove(task)
            else:
                task["done"] = not task["done"]
        else:
            tasks.append({"id": f"t{self.rng.randrange(10**6)}", "text": self.rng.choice(LINES), "done": False})
        return self.ask("PUT", "todos", json={"revision": held.get("revision", 0), "lists": lists})

    def act_own_file(self) -> Any:
        path = self.who.case.path / self.rng.choice(("list.txt", "scans/deed.txt", "scans/map.txt"))
        if path.is_file() and self.rng.random() < 0.3:
            path.unlink()
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"{self.rng.choice(LINES)}\n", encoding="utf-8")
        return True
