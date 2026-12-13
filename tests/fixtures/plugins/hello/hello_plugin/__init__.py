"""The test plugin: a route, a secret kept through the host, a stop hook and a submodule.

Everything a plugin may use is the `host` handed to `register`, so this imports
nothing of Azimut's.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel

from . import words

#: How many times `register` ran in this process, so a test can tell a plugin
#: switched off and on again from one registered twice.
REGISTERED = 0
#: How many times the plugin was stopped, as a process it started would be ended.
STOPPED = 0
#: Whether `register` last ran with an event loop running in its thread, which a
#: plugin's code must never block.
ON_THE_LOOP: bool | None = None


class SecretIn(BaseModel):
    value: str | None


def _running_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def register(host: Any) -> None:
    global REGISTERED, ON_THE_LOOP
    REGISTERED += 1
    ON_THE_LOOP = _running_loop()

    @host.on_stop
    def stopped() -> None:
        global STOPPED
        STOPPED += 1

    @host.router.get("/greet")
    def greet(name: str = "analyst") -> dict[str, Any]:
        return {
            "text": words.greeting(name),
            "api": host.api_version,
            "app": host.app_version,
            "data": str(host.data_dir),
        }

    @host.router.put("/secret")
    def keep(body: SecretIn) -> dict[str, bool]:
        host.write_secret("token", body.value)
        return {"kept": body.value is not None}

    @host.router.get("/secret")
    def read() -> dict[str, str | None]:
        return {"value": host.read_secret("token")}
