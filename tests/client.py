import json
import os
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:" + os.getenv("EVENTHUB_PORT","8080")
PASSWORD = "EventhubDemo2026"


def request(path, data=None, token=None):
    headers = {"Content-Type":"application/json"}
    if token:
        headers["Authorization"]="Bearer "+token
    req = urllib.request.Request(BASE+path, None if data is None else json.dumps(data).encode(),headers)
    try:
        response = urllib.request.urlopen(req,timeout=10)
    except urllib.error.HTTPError as exc:
        response=exc
    with response as handle:
        body=handle.read()
        if handle.headers["Content-Type"].startswith("application/json"):
            body=json.loads(body)
        return handle.code,body,handle.headers.get("X-Trace")


def post(name,data=None,token=None):
    status,body,trace=request("/api/"+name,{} if data is None else data,token)
    if status>=400:
        raise AssertionError((name,status,body))
    return body,trace


def login(role):
    return post("login",{"email":role+"@demo.test","password":PASSWORD})[0]["token"]


def wait(fn,seconds=10):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if result:=fn():
            return result
        time.sleep(.09)
    raise AssertionError("Délai dépassé")
