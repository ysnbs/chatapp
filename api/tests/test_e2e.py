"""
End-to-end tests against a running stack (README sections 1-6).

    API_URL=http://localhost:8000 pytest api/tests -v

Requires: pytest, httpx, websockets.
"""
import asyncio
import json
import os
import uuid

import httpx
import pytest
import websockets

API = os.environ.get("API_URL", "http://localhost:8000")
WS = API.replace("http", "ws", 1)


def uname(prefix="u"):
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def register_login(username=None, password="secret123"):
    username = username or uname()
    r = httpx.post(f"{API}/auth/register", json={"username": username, "password": password})
    assert r.status_code == 201, r.text
    r = httpx.post(f"{API}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    d = r.json()
    return {"id": d["user_id"], "token": d["access_token"], "username": username}


def hdr(u):
    return {"Authorization": f"Bearer {u['token']}"}


def open_conv(a, b):
    r = httpx.post(f"{API}/conversations", json={"user_id": b["id"]}, headers=hdr(a))
    assert r.status_code == 200, r.text
    return r.json()["id_conv"]


async def recv_until(ws, pred, timeout=5.0):
    """Read frames until pred(frame) is true; returns that frame."""
    async def _loop():
        while True:
            d = json.loads(await ws.recv())
            if pred(d):
                return d
    return await asyncio.wait_for(_loop(), timeout)


def ws_url(u):
    return f"{WS}/ws?token={u['token']}"


# ---------------------------------------------------------------- REST

def test_static_client_served():
    r = httpx.get(f"{API}/client/")
    assert r.status_code == 200 and "<html" in r.text.lower()


def test_register_login_and_duplicate():
    u = register_login()
    r = httpx.post(f"{API}/auth/register", json={"username": u["username"], "password": "secret123"})
    assert r.status_code == 409
    r = httpx.post(f"{API}/auth/login", json={"username": u["username"], "password": "wrong"})
    assert r.status_code == 401


def test_long_password_login_is_not_500():
    u = register_login()
    r = httpx.post(f"{API}/auth/login", json={"username": u["username"], "password": "x" * 100})
    assert r.status_code in (401, 422), r.status_code


def test_multibyte_password_over_72_bytes_is_not_500():
    # 30 characters, 120 bytes in UTF-8: passes the character limit, exceeds the bcrypt limit
    r = httpx.post(f"{API}/auth/register", json={"username": uname(), "password": "😀" * 30})
    assert r.status_code == 422, r.status_code


def test_concurrent_register_is_not_500():
    async def run():
        async with httpx.AsyncClient(timeout=60) as c:
            for _ in range(3):
                body = {"username": uname("race"), "password": "secret123"}
                rs = await asyncio.gather(*[c.post(f"{API}/auth/register", json=body) for _ in range(20)])
                codes = [r.status_code for r in rs]
                assert codes.count(201) == 1, codes
                assert all(code in (201, 409) for code in codes), codes

    asyncio.run(run())


def test_users_requires_auth_and_lists():
    assert httpx.get(f"{API}/users").status_code in (401, 403)
    u = register_login()
    r = httpx.get(f"{API}/users", headers=hdr(u))
    assert r.status_code == 200
    assert any(x["id"] == u["id"] for x in r.json())


def test_conversation_get_or_create():
    a, b = register_login(), register_login()
    c1 = open_conv(a, b)
    assert open_conv(b, a) == c1
    r = httpx.post(f"{API}/conversations", json={"user_id": a["id"]}, headers=hdr(a))
    assert r.status_code == 400
    r = httpx.post(f"{API}/conversations", json={"user_id": 10**9}, headers=hdr(a))
    assert r.status_code == 404
    c = register_login()
    r = httpx.get(f"{API}/conversations/{c1}/messages", headers=hdr(c))
    assert r.status_code == 404


def test_concurrent_conversation_creation_single_row():
    async def run():
        async with httpx.AsyncClient(timeout=60) as c:
            for _ in range(3):
                a, b = register_login(), register_login()
                rs = await asyncio.gather(*[
                    c.post(
                        f"{API}/conversations",
                        json={"user_id": (b if i % 2 else a)["id"]},
                        headers=hdr(a if i % 2 else b),
                    )
                    for i in range(20)
                ])
                assert all(r.status_code == 200 for r in rs), [r.status_code for r in rs]
                assert len({r.json()["id_conv"] for r in rs}) == 1

    asyncio.run(run())


# ---------------------------------------------------------------- WebSocket

def test_ws_rejects_bad_token():
    async def run():
        with pytest.raises(Exception):
            async with websockets.connect(f"{WS}/ws?token=garbage") as ws:
                await ws.recv()
    asyncio.run(run())


def test_live_message_ack_and_delivered():
    a, b = register_login(), register_login()
    conv = open_conv(a, b)

    async def run():
        async with websockets.connect(ws_url(a)) as wa, websockets.connect(ws_url(b)) as wb:
            await asyncio.sleep(0.3)
            await wa.send(json.dumps({"type": "message", "conv_id": conv, "content": "hello"}))
            ack = await recv_until(wa, lambda d: d["type"] == "ack")
            got = await recv_until(wb, lambda d: d["type"] == "message")
            assert got["content"] == "hello" and got["sender_id"] == a["id"]
            assert ack["message"]["id"] == got["id"]
            return got["id"]

    mid = asyncio.run(run())
    hist = httpx.get(f"{API}/conversations/{conv}/messages", headers=hdr(a)).json()
    assert [m for m in hist if m["id"] == mid][0]["status"] == "delivered"


def test_offline_delivery_then_seen():
    a, b = register_login(), register_login()
    conv = open_conv(a, b)

    async def run():
        async with websockets.connect(ws_url(a)) as wa:
            await wa.send(json.dumps({"type": "message", "conv_id": conv, "content": "offline msg"}))
            ack = await recv_until(wa, lambda d: d["type"] == "ack")
            assert ack["message"]["status"] == "send"
            mid = ack["message"]["id"]

            async with websockets.connect(ws_url(b)) as wb:
                got = await recv_until(wb, lambda d: d["type"] == "message")
                assert got["id"] == mid
                st = await recv_until(wa, lambda d: d["type"] == "status")
                assert st["status"] == "delivered" and mid in st["message_ids"]

                # unread count before seen
                s = httpx.get(f"{API}/conversations", headers=hdr(b)).json()
                assert [x for x in s if x["id_conv"] == conv][0]["unread_count"] == 1

                await wb.send(json.dumps({"type": "seen", "conv_id": conv}))
                st = await recv_until(wa, lambda d: d["type"] == "status" and d["status"] == "seen")
                assert mid in st["message_ids"]
            return mid

    mid = asyncio.run(run())
    hist = httpx.get(f"{API}/conversations/{conv}/messages", headers=hdr(b)).json()
    assert [m for m in hist if m["id"] == mid][0]["status"] == "seen"
    s = httpx.get(f"{API}/conversations", headers=hdr(b)).json()
    assert [x for x in s if x["id_conv"] == conv][0]["unread_count"] == 0


def test_seen_is_never_overwritten_by_delivered():
    """Receiver marks seen the instant it receives: final status must stay 'seen'."""
    a, b = register_login(), register_login()
    conv = open_conv(a, b)

    async def run():
        ids = []
        async with websockets.connect(ws_url(a)) as wa, websockets.connect(ws_url(b)) as wb:
            await asyncio.sleep(0.3)

            async def receiver():
                while len(ids) < 20:
                    d = json.loads(await wb.recv())
                    if d["type"] == "message":
                        ids.append(d["id"])
                        await wb.send(json.dumps({"type": "seen", "conv_id": conv}))

            task = asyncio.create_task(receiver())
            for i in range(20):
                await wa.send(json.dumps({"type": "message", "conv_id": conv, "content": f"m{i}"}))
            await asyncio.wait_for(task, 10)
            await asyncio.sleep(1.0)
        return ids

    asyncio.run(run())
    hist = httpx.get(f"{API}/conversations/{conv}/messages", headers=hdr(a)).json()
    bad = [m["id"] for m in hist if m["status"] != "seen"]
    assert not bad, f"messages left non-seen after being seen: {bad}"


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        json.dumps([1, 2]),
        json.dumps({"type": "message", "conv_id": "x", "content": "hi"}),
        json.dumps({"type": "message", "conv_id": 1, "content": 123}),
        json.dumps({"type": "message", "conv_id": 1, "content": ["a"]}),
        json.dumps({"type": "message", "conv_id": 1, "content": "x" * 10001}),
        json.dumps({"type": "seen", "conv_id": "nope"}),
    ],
)
def test_ws_survives_malformed_payloads(payload):
    a, b = register_login(), register_login()
    conv = open_conv(a, b)

    async def run():
        async with websockets.connect(ws_url(a)) as wa:
            await wa.send(payload)
            # the socket must still be usable afterwards
            await wa.send(json.dumps({"type": "message", "conv_id": conv, "content": "still alive"}))
            ack = await recv_until(wa, lambda d: d["type"] == "ack")
            assert ack["message"]["content"] == "still alive"

    asyncio.run(run())


def test_ws_bool_conv_id_rejected():
    a, b = register_login(), register_login()
    open_conv(a, b)

    async def run():
        async with websockets.connect(ws_url(a)) as wa:
            await wa.send(json.dumps({"type": "message", "conv_id": True, "content": "hi"}))
            d = await recv_until(wa, lambda d: d["type"] in ("error", "ack"))
            assert d["type"] == "error", d

    asyncio.run(run())


def test_cannot_post_in_foreign_conversation():
    a, b, c = register_login(), register_login(), register_login()
    conv = open_conv(a, b)

    async def run():
        async with websockets.connect(ws_url(c)) as wc:
            await wc.send(json.dumps({"type": "message", "conv_id": conv, "content": "intrude"}))
            d = await recv_until(wc, lambda d: d["type"] in ("error", "ack"))
            assert d["type"] == "error"

    asyncio.run(run())
