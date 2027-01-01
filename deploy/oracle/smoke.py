"""Checks a running install from the outside. CI only: it pretends to be tailscale serve."""

import io
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://localhost:8080"
LOGIN = {"Tailscale-User-Login": "tester@example.com"}


def call(method, path, headers, body=None, content_type="application/json"):
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    request = urllib.request.Request(BASE + path, data=data, method=method, headers=dict(headers))
    if data is not None:
        request.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw[:1] in b"[{" else raw
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def expect(label, got, wanted):
    assert got == wanted, f"{label}: expected {wanted}, got {got}"
    print("ok  ", label)


def upload(headers, image, name, kind):
    boundary = uuid.uuid4().hex
    out = io.BytesIO()
    for key, value in {"name": name, "type": kind, "skip_ai": "true"}.items():
        out.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    out.write(
        f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="i.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n".encode()
    )
    out.write(image + f"\r\n--{boundary}--\r\n".encode())
    return call("POST", "/api/v1/items", headers, out.getvalue(), f"multipart/form-data; boundary={boundary}")


DRAW = """
import sys
from PIL import Image, ImageDraw, ImageFilter
color = sys.argv[1]
im = Image.new("RGB", (2400, 3200), (205, 196, 184))
d = ImageDraw.Draw(im)
d.polygon([(800,700),(1000,600),(1400,600),(1600,700),(2100,1200),(1850,1500),(1650,1300),
           (1650,2600),(750,2600),(750,1300),(550,1500),(300,1200)], fill=color)
im.filter(ImageFilter.GaussianBlur(3)).save(sys.stdout.buffer, "JPEG", quality=90)
"""


def draw(color):
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "python", "-c", DRAW, color],
        check=True,
        capture_output=True,
    ).stdout


spoof = {"Remote-User": "intruder", "Remote-Email": "intruder@example.com"}
expect("no Tailscale account is refused", call("GET", "/", {})[0], 403)
expect("made-up identity is refused", call("POST", "/api/v1/auth/sync", spoof, {})[0], 403)

status, me = call("POST", "/api/v1/auth/sync", LOGIN | spoof, b"")
expect("sign-in", status, 200)
expect("identity comes from Tailscale only", me["email"], "tester@example.com")
auth = LOGIN | {"Authorization": "Bearer " + me["access_token"]}
call("POST", "/api/v1/users/me/onboarding/complete", auth, b"")

expect("homes", call("GET", "/api/v1/homes", auth)[0], 200)
status, homes = call("POST", "/api/v1/homes", auth, {"name": "Beach house", "timezone": "Europe/Madrid"})
expect("add a home", status, 201)
print("     homes:", [h["name"] for h in homes])
expect("calendar", call("GET", "/api/v1/calendar", auth)[0], 200)

items = []
for color, name in (("#1f3a5f", "Navy shirt"), ("#8c2f39", "Red shirt"), ("#3f6b4f", "Green shirt")):
    status, item = upload(auth, draw(color), name, "shirt")
    expect("upload " + name, status, 201)
    items.append(item["id"])

started = time.time()
for item in items:
    status, answer = call("POST", f"/api/v1/items/{item}/remove-background", auth, {})
    assert status == 200, (status, answer)
for item in items:
    while True:
        state = call("GET", f"/api/v1/items/{item}", auth)[1]
        if state["status"] != "processing":
            break
        assert time.time() - started < 600, "background removal took over 10 minutes"
        time.sleep(1)
    expect("background removed", (state["status"], bool(state["original_image_path"])), ("ready", True))
print(f"     {len(items)} photos in {time.time() - started:.0f} s")
