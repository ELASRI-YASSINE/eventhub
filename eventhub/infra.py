"""Transport, persistence and telemetry adapters."""
import contextvars
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path

DATA = Path(os.getenv("EVENTHUB_DATA", ".data"))
BASE = int(os.getenv("EVENTHUB_PORT", "8080"))
PORTS = dict(gateway=BASE, catalog=BASE+1, orders=BASE+2, payment=BASE+3,
             baas=BASE+4, broker=BASE+5)
TRACE = contextvars.ContextVar("trace", default="")
SPAN = contextvars.ContextVar("span", default="")


class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


@contextmanager
def db(name, write=False):
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATA / f"{name}.sqlite", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def jsonstr(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def span(service, operation, started, status, trace=None, parent=None, identity=None):
    item = dict(trace=trace or TRACE.get(), span=identity or SPAN.get(),
                parent=parent, service=service, operation=operation, status=status,
                ms=round((time.perf_counter()-started)*1000, 2))
    with db("telemetry", True) as conn:
        conn.execute("INSERT INTO spans VALUES (?)", (jsonstr(item),))
    print(jsonstr(item), flush=True)


def call(service, path, data=None, timeout=3):
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORTS[service]}{path}",
        data=None if data is None else jsonstr(data).encode(),
        headers={"Content-Type":"application/json", "X-Trace":TRACE.get(),
                 "X-Parent":SPAN.get()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.load(res)
    except urllib.error.HTTPError as exc:
        raise Problem(exc.code, json.load(exc)["error"]) from exc
    except (OSError, TimeoutError) as exc:
        raise Problem(503, f"{service} indisponible") from exc


def uid():
    return uuid.uuid4().hex
