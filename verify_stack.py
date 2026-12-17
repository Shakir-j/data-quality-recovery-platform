"""Optional live integration check. Requires running servers and briefly stops this project's DB."""
import argparse
from http.client import HTTPConnection
import json
import time

from dev import compose

ORIGIN = "http://127.0.0.1:5173"
READY = "/health/ready"


def request(path, status, method="GET", cookie=None):
    headers = {"Origin": ORIGIN, "X-DQP-Request": "1"}
    if cookie:
        headers["Cookie"] = cookie
    connection = HTTPConnection("127.0.0.1", 5173, timeout=10)
    try:
        connection.request(method, "/api/v1" + path, headers=headers)
        response = connection.getresponse()
        if response.status != status:
            raise AssertionError(f"{method} {path} expected {status}, got {response.status}")
        body = response.read()
        data = json.loads(body) if body else None
        if status == 503:
            error = data["error"]
            assert error["code"] == "UNAVAILABLE" and error["retryable"] is True
            assert set(error) == {"code", "request_id", "retryable", "message"}
        return data, response.getheader("Set-Cookie", "").split(";")[0]
    finally:
        connection.close()


def verify():
    request(READY, 200)
    workspace, cookie = request("/session", 201, "POST")
    assert cookie.startswith("dqp_local=")
    assert request("/session", 200, "POST", cookie)[0] == workspace
    print("Proxy and session creation/resume passed.")
    try:
        compose("stop", "db")
        assert request("/health/live", 200)[0] == {"status": "live"}
        request(READY, 503)
        request("/session", 503, cookie=cookie)
        print("Liveness, readiness and session error handling during outage passed.")
    finally:
        compose("start", "db")
    deadline = time.monotonic() + 45
    while True:
        try:
            request(READY, 200)
            break
        except AssertionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)
    assert request("/session", 200, cookie=cookie)[0] == workspace
    request("/session", 204, "DELETE", cookie)
    request("/session", 401, cookie=cookie)
    print("Reconnection, persisted workspace and revocation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restart-db", action="store_true", required=True)
    parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without optimization so assertions are active.")
    verify()
