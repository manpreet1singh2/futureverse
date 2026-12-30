"""ComfyUI client against a fake local server, dashboard security, workflows."""
import json, re, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import cv2, numpy as np, pytest
from futureverse import comfy, db, editing, identity, pipeline, stories
from futureverse.config import ROOT, save_local
from futureverse.media import ff, probe


@pytest.fixture
def server(tmp_path):
    clip = tmp_path / "src.mp4"; ff("-f", "lavfi", "-i", "testsrc=s=176x320:r=24:d=2", "-pix_fmt", "yuv420p", clip)
    log = {"prompts": [], "oom": 0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def out(self, b, t="application/json"):
            self.send_response(200); self.send_header("Content-Type", t); self.end_headers(); self.wfile.write(b)
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/upload/image": return self.out(b'{"name":"up.png"}')
            if self.path == "/prompt": log["prompts"].append(json.loads(body)["prompt"]); return self.out(b'{"prompt_id":"p"}')
            self.out(b"{}")
        def do_GET(self):
            if self.path == "/object_info":
                nodes = {n["class_type"] for w in comfy.workflows_needed() for n in json.loads((ROOT / "workflows/comfyui" / w).read_text()).values()} - {"CFGNorm"}
                return self.out(json.dumps({n: {"input": {"required": {"vae_name": [["ae.safetensors"]]}}} for n in nodes}).encode())
            if self.path.startswith("/history"):
                if log["oom"]:
                    log["oom"] -= 1; return self.out(b'{"p":{"status":{"status_str":"error","messages":["out of memory"]}}}')
                return self.out(b'{"p":{"status":{"status_str":"success"},"outputs":{"9":{"images":[{"filename":"a.mp4","subfolder":"","type":"output"}]}}}}')
            self.out(clip.read_bytes(), "video/mp4")
    s = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
    save_local({"comfyui_url": f"http://127.0.0.1:{s.server_port}"})
    yield log
    s.shutdown()


SCENE = json.loads((ROOT / "content/episodes.json").read_text())[2]["scenes"][0]


def test_long_scenes_continue_from_the_last_frame(server, tmp_path):
    k = tmp_path / "k.png"; cv2.imwrite(str(k), np.zeros((32, 32, 3), np.uint8))
    out = comfy.animate(SCENE, k, tmp_path / "o.mp4", 6.5, 5)
    frames = [n["inputs"]["length"] for p in server["prompts"] for n in p.values() if "length" in n["inputs"]]
    assert frames[0] == 121 and len(frames) == 2 and all((f - 1) % 4 == 0 for f in frames) and probe(out)["duration"] > 3


def test_out_of_memory_uses_shorter_pieces(server, tmp_path):
    server["oom"] = 1; k = tmp_path / "k.png"; cv2.imwrite(str(k), np.zeros((32, 32, 3), np.uint8))
    comfy.animate(SCENE, k, tmp_path / "o.mp4", 5, 5)
    assert [n["inputs"]["length"] for p in server["prompts"] for n in p.values() if "length" in n["inputs"]][:2] == [121, 81]


def test_preflight_names_what_is_missing(server):
    m = " ".join(comfy.preflight(comfy.workflows_needed()))
    assert "CFGNorm" in m and "wan2.2_vae.safetensors" in m and "ae.safetensors" not in m.replace("vae.safetensors", "")


def test_story_text_cannot_change_the_graph():
    g = comfy.graph("keyframe_zimage.json", prompt='"},"99":{"class_type":"Evil"}', seed=1)
    assert "99" not in g and not re.search(r"\{\{", json.dumps(g))


def test_inconsistent_face_becomes_a_silhouette(monkeypatch, tmp_path):
    m = pipeline.master("FV-C02"); m.parent.mkdir(parents=True); cv2.imwrite(str(m), np.zeros((8, 8, 3), np.uint8))
    monkeypatch.setattr(comfy, "keyframe", lambda s, k, *a: cv2.imwrite(str(k), np.zeros((8, 8, 3), np.uint8)))
    monkeypatch.setattr(comfy, "animate", lambda *a: None)
    v = iter([1, 1, 1, -1] * 9); monkeypatch.setattr(identity, "embed", lambda i: np.array([[1.0, 0]]))
    monkeypatch.setattr(identity, "cosine", lambda a, b: .1)
    used, res = pipeline._make_scene({"seed": 1}, SCENE, tmp_path / "s.mp4", 4, "comfyui", stories.characters())
    assert used["characters"] == [] and "silhouette" in used["visual"] and res is None


def test_captions_cover_the_script_in_order():
    s = json.loads((ROOT / "content/episodes.json").read_text())[0]; t, scenes = 0, []
    for x in s["scenes"]:
        ls = [{**l, "start": t + i * 2, "end": t + i * 2 + 1.8} for i, l in enumerate(x["lines"])]; scenes.append({"start": t, "dur": 5, "lines": ls}); t += 5
    c = editing.cues({"scenes": scenes, "total": t})
    assert " ".join(x["text"] for x in c).split() == " ".join(l["text"] for x in s["scenes"] for l in x["lines"]).split()
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(c, c[1:])) and "{" not in editing._safe("{\\b1}x")


# ---- dashboard
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FUTUREVERSE_ADMIN_PASSWORD", "a-long-test-password")
    from futureverse.dashboard import create_app
    return create_app().test_client()


def test_dashboard_needs_password_csrf_and_local_host(client):
    H = {"base_url": "http://127.0.0.1"}
    assert client.get("/api/state", **H).status_code == 401 and client.get("/", base_url="http://evil.example").status_code == 403
    assert client.post("/login", json={"password": "wrong"}, **H).status_code == 401
    assert client.post("/login", json={"password": "a-long-test-password"}, **H).status_code == 200
    assert client.post("/api/pause", json={}, **H).status_code == 403
    with client.session_transaction(**H) as s: c = {"X-CSRF": s["csrf"]}
    rid = stories.create()
    for a, b in (("pause", {}), ("stop", {}), ("resume", {}), ("caption", {"id": rid, "text": "New"}), ("settings", {"key": "posts_per_24h", "value": 5})):
        assert client.post("/api/" + a, json=b, headers=c, **H).status_code == 200, a
    for a, b in (("approve", {"id": rid}), ("settings", {"key": "posts_per_24h", "value": 50}), ("settings", {"key": "comfyui_url", "value": "http://x"}), ("nope", {})):
        assert client.post("/api/" + a, json=b, headers=c, **H).status_code == 400, a
    s = client.get("/api/state", **H).json
    assert s["settings"]["posts_per_24h"] == 5 and s["reels"][0]["caption"] == "New"


def test_dashboard_never_returns_tokens(client, monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "topsecrettoken99"); H = {"base_url": "http://127.0.0.1"}
    db.run("INSERT INTO events(ts,level,area,message) VALUES(1,'error','x','topsecrettoken99')")
    client.post("/login", json={"password": "a-long-test-password"}, **H)
    assert "topsecret" not in client.get("/api/state", **H).text


# ---- repository safety
def test_workflows_are_safe():
    for f in (ROOT / ".github/workflows").glob("*.yml"):
        t = f.read_text()
        assert "pull_request_target" not in t and "permissions:" in t and "timeout-minutes" in t, f.name
        if "self-hosted" in t: assert "FUTUREVERSE_RUNNER == 'on'" in t and "pull_request" not in t and "repository.private" in t


def test_no_secrets_in_repository():
    pat = re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|EAA[A-Za-z0-9]{40,}|ya29\.[\w-]{30,}")
    for f in ROOT.rglob("*"):
        if f.is_file() and not {".git", "data", ".venv", ".venv-test", ".venv-studio", "node_modules"} & set(f.parts) and f.suffix in (".py", ".json", ".md", ".yml", ".txt", ".js", ".html", ".example", ""):
            assert not pat.search(f.read_text(errors="ignore")), f


def test_sound_mix_accepts_any_seed_a_test_film_can_have():
    from futureverse import sound
    assert sound.drone(2, abs(-3)).shape == (96000,) and sound.effect("rain", 2, 3).any()
    assert "abs(r[\"episode_no\"])" in (ROOT / "futureverse/pipeline.py").read_text()
