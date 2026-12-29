import json, re, sqlite3, time
import pytest
from futureverse import costguard, db, instagram, net, publisher, scheduler, security, simulate, stories, youtube
from futureverse.config import ROOT, save_local
from futureverse.net import ApiError

SEEDS = json.loads((ROOT / "content/episodes.json").read_text())


# ---- stories and characters
def test_every_seed_is_valid_and_original():
    fps = [stories.fingerprint(s) for s in SEEDS]
    assert len(SEEDS) == 50 and all(not stories.validate(s) for s in SEEDS)
    assert max(stories.similarity(a, b) for i, a in enumerate(fps) for b in fps[:i]) < .55


def test_renaming_a_character_is_not_original():
    s = json.loads(json.dumps(SEEDS[2])); db.add_reel(s, stories.fingerprint(s), "x")
    copy = json.loads(json.dumps(s).replace("Idris Vale", "Kael Orsova").replace("FV-C02", "FV-C05")); copy["title"] = "New Title"
    assert stories.novelty(copy) < .1


def test_stories_never_repeat_and_missing_model_is_reported(monkeypatch):
    ids = [stories.create() for _ in SEEDS]
    assert len({r["title"] for r in db.rows("SELECT title FROM reels")}) == len(ids) == 50
    monkeypatch.setattr(stories, "ask_local_model", lambda p: (_ for _ in ()).throw(ConnectionError("offline")))
    with pytest.raises(RuntimeError, match="local story model"):
        stories.create()


def test_test_films_do_not_use_up_stories():
    a, b = stories.create(is_test=True), stories.create()
    r = {x["id"]: x for x in db.rows("SELECT id,title,episode_no FROM reels")}
    assert r[a]["title"] == r[b]["title"] and r[a]["episode_no"] == -1 and r[b]["episode_no"] == 1


def test_bad_model_output_is_rejected_then_corrected(monkeypatch):
    monkeypatch.setattr(stories, "seed_candidates", lambda t=False: [])
    answers, prompts = [{"title": "x"}, dict(SEEDS[1])], []
    monkeypatch.setattr(stories, "ask_local_model", lambda p: prompts.append(p) or answers.pop(0))
    assert stories.create("A") and "rejected" in prompts[1]


def test_characters_are_adults_with_full_profiles():
    cast = stories.characters()
    for c in cast.values():
        assert c["adult"] and c["voice"]["name"] and c["id"]
        if c["human"]: assert c["age_appearance"] >= 18
        if c["face_lock"]: assert set(c["references"]) == {"master", "front", "profile", "full_body", "wardrobe", "expression"}
    for key in ("voice", "voice_hi"):
        voices = [(c[key]["name"], c[key]["speed"], c[key]["effect"]) for c in cast.values()]
        assert len(set(voices)) == len(voices)
    assert all(c["voice_hi"]["name"][0] == "h" for c in cast.values())


def test_hindi_is_spoken_and_english_is_shown():
    from futureverse import editing, voice
    line = SEEDS[0]["scenes"][0]["lines"][0]
    assert re.search(r"[\u0900-\u097F]", voice.spoken(line)) and not re.search(r"[\u0900-\u097F]", line["text"])
    assert all(re.search(r"[\u0900-\u097F]{2}", l["hi"]) for s in SEEDS for x in s["scenes"] for l in x["lines"])
    bad = json.loads(json.dumps(SEEDS[0])); del bad["scenes"][0]["lines"][0]["hi"]
    assert any("Hindi" in e for e in stories.validate(bad))


def test_locked_look_is_in_the_prompt_word_for_word():
    s = next(x for x in SEEDS[2]["scenes"] if x["characters"]); c = stories.characters()["FV-C02"]
    assert c["face_lock"] in stories.shot_prompt(s) and c["wardrobe_lock"] in stories.motion_prompt(s)


# ---- cost guard and secrets
@pytest.mark.parametrize("url", ["https://api.openai.com/v1/videos", "http://graph.facebook.com/x", "https://graph.facebook.com.evil.io/", "https://www.googleapis.com/compute/v1/x", "https://graph.facebook.com:8443/x", "https://127.0.0.1.evil.io/"])
def test_unlisted_destinations_are_blocked(url):
    with pytest.raises(costguard.CostBlocked):
        costguard.check(url)
    assert costguard.report()["calls_24h"][0]["blocked"] == 1


def test_any_spend_stops_outside_calls():
    assert costguard.spent() == 0
    costguard.check("https://graph.facebook.com/x")
    db.run("INSERT INTO spend(ts,provider,amount_inr,note) VALUES(1,'x',1,'')")
    with pytest.raises(costguard.CostBlocked):
        costguard.check("https://graph.facebook.com/x")


def test_tokens_are_masked(monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "supersecretvalue")
    t = security.mask("a supersecretvalue ghp_" + "A" * 36 + " access_token=abc123 Authorization: Bearer zzz")
    assert "supersecret" not in t and "ghp_" not in t and "abc123" not in t and "zzz" not in t
    db.event("error", "x", "supersecretvalue"); assert "supersecret" not in db.rows("SELECT message FROM events")[0]["message"]


# ---- scheduler and publishing
def live(platform="instagram", n=1):
    save_local({"platforms": {platform: {"enabled": True}}}); db.put("simulation_passed", True)
    out = []
    for i in range(n):
        from futureverse.config import home
        f = home() / f"{platform}{i}.mp4"; f.write_bytes(f"{platform}{i}".encode())
        rid = db.add_reel({"title": f"{platform}{i}", "category": "A", "scenes": []}, [{}, []], "c")
        db.set_reel(rid, status="approved", backend="comfyui", video_path=str(f), video_sha=publisher.sha(f)); out.append(rid)
    return out


def fake_ig(mp, publish, status="FINISHED"):
    for k, v in dict(limit=lambda: (0, 50), upload=lambda *a: "c1", wait_ready=lambda *a: None, publish=publish, status=lambda c: status, permalink=lambda m: None).items():
        mp.setattr(instagram, k, v)


@pytest.mark.parametrize("n,gap", [(13, 86400 / 13), (10, 8640), (5, 17280)])
def test_next_slot_follows_last_success(n, gap):
    save_local({"posts_per_24h": n}); r = live()[0]; now = time.time()
    db.run("INSERT INTO publications(id,reel_id,platform,state,published) VALUES('a',?,'instagram','published',?)", r, now - 100)
    assert scheduler.next_time("instagram", now) == pytest.approx(now - 100 + gap)


def test_missed_slots_do_not_cause_a_burst(monkeypatch):
    r = live(n=4); sent = []; fake_ig(monkeypatch, lambda c: sent.append(c) or "m")
    db.run("INSERT INTO publications(id,reel_id,platform,state,published) VALUES('a',?,'instagram','published',?)", r[0], time.time() - 5 * 86400)
    [publisher.tick("instagram") for _ in range(5)]
    assert len(sent) == 1


def test_switched_off_paused_and_stopped_publish_nothing(monkeypatch):
    live(); sent = []; fake_ig(monkeypatch, lambda c: sent.append(c) or "m")
    for k in ("paused", "emergency_stop"):
        db.put(k, True); publisher.tick("instagram"); db.put(k, False)
    db.put("simulation_passed", False); publisher.tick("instagram"); db.put("simulation_passed", True)
    save_local({"platforms": {"instagram": {"enabled": False}}}); publisher.tick("instagram")
    assert not sent


def test_unknown_result_is_never_resent(monkeypatch):
    live(n=2); calls = []
    def lost(c): calls.append(c); raise ApiError("timeout")
    fake_ig(monkeypatch, lost, status="IN_PROGRESS")
    [publisher.tick("instagram") for _ in range(4)]
    assert len(calls) == 1 and db.one("SELECT state FROM publications")["state"] == "uncertain"
    fake_ig(monkeypatch, lost, status="PUBLISHED"); publisher.tick("instagram")
    assert len(calls) == 1 and db.one("SELECT state FROM publications")["state"] == "published"


def test_restart_during_publish_is_checked_first(monkeypatch):
    r = live()[0]; sent = []; fake_ig(monkeypatch, lambda c: sent.append(c) or "m", status="PUBLISHED")
    db.run("INSERT INTO publications(id,reel_id,platform,state,remote_id,attempts,updated) VALUES('a',?,'instagram','publishing','c1',1,?)", r, time.time() - 9000)
    publisher.tick("instagram")
    assert not sent and db.one("SELECT state FROM publications")["state"] == "published"


def test_database_refuses_a_second_record():
    r = live()[0]; q = "INSERT INTO publications(id,reel_id,platform,state) VALUES(?,?,'instagram','queued')"
    db.run(q, "a", r)
    with pytest.raises(sqlite3.IntegrityError):
        db.run(q, "b", r)


def test_video_changed_after_approval_is_not_published(monkeypatch, private_home):
    live(); sent = []; fake_ig(monkeypatch, lambda c: sent.append(c) or "m")
    (private_home / "instagram0.mp4").write_bytes(b"changed"); publisher.tick("instagram")
    assert not sent and db.one("SELECT status FROM reels")["status"] == "review"


def test_expired_token_and_quota_put_platform_on_hold(monkeypatch):
    live("youtube"); monkeypatch.setattr(youtube, "start_session", lambda *a: (_ for _ in ()).throw(ApiError("q", 403, {"error": {"errors": [{"reason": "quotaExceeded"}]}}, True)))
    publisher.tick("youtube"); assert "quota" in scheduler.gate("youtube")
    live("instagram"); fake_ig(monkeypatch, None)
    monkeypatch.setattr(instagram, "upload", lambda *a: (_ for _ in ()).throw(ApiError("t", 400, {"error": {"code": 190}}, True)))
    publisher.tick("instagram"); assert "Authorise again" in scheduler.gate("instagram")


def test_test_films_and_previz_can_never_be_claimed():
    r = live(n=2); db.set_reel(r[0], is_test=1); db.set_reel(r[1], backend="previz")
    assert publisher.claim("instagram") is None


def test_official_labels_are_sent(monkeypatch, private_home):
    monkeypatch.setenv("IG_USER_ID", "1"); monkeypatch.setenv("IG_ACCESS_TOKEN", "t" * 12); seen = []
    def req(m, u, **k): seen.append((u, k)); return {"id": "9"}, 200, {"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=1"}
    monkeypatch.setattr(instagram, "request", req); monkeypatch.setattr(youtube, "request", req); monkeypatch.setattr(youtube, "access_token", lambda: "x")
    f = private_home / "v.mp4"; f.write_bytes(b"123"); instagram.upload(f, "c"); youtube.start_session(f, "t", "d", [])
    assert seen[0][1]["form"]["is_ai_generated"] == "true" and seen[1][1]["headers"]["file_size"] == "3"
    assert seen[2][1]["body"]["status"]["containsSyntheticMedia"] is True
    assert not any("t" * 12 in u for u, _ in seen)


def test_three_day_rehearsal():
    r = simulate.run(5, 2); assert r["passed"], r


# ---- cloud posting (GitHub Actions)
FUTURE = json.loads((ROOT / "content/episodes_future.json").read_text())
NEWS_ITEM = {"source": "TechCrunch", "title": "Study finds AI chatbots abandon safe advice when users push back", "url": "https://techcrunch.com/x",
             "summary": "Researchers tested 12 chatbots and found that many changed a correct answer after the user disagreed three times.", "published": time.time() - 3600}


def fresh(n=None):
    return [dict(e, written=time.time() - 60, rules=2) for e in FUTURE[:n]]


def cloud_env(mp, posts, limit=(0, 50)):
    save_local({"cloud_backend": "previz", "natural_voice": {"on": False}})          # these older tests describe the storyboard timing
    from futureverse import cloud
    mp.setenv("FUTUREVERSE_CLOUD", "on"); mp.setenv("IG_USER_ID", "1"); mp.setenv("IG_ACCESS_TOKEN", "t" * 12)
    mp.setattr(cloud, "all_episodes", lambda: SEEDS + fresh())
    mp.setattr(cloud, "account_posts", lambda: posts); mp.setattr(instagram, "limit", lambda: limit)
    return cloud


def test_cloud_posts_the_next_unposted_episode_and_never_repeats(monkeypatch):
    now = time.time()
    c = cloud_env(monkeypatch, [])
    assert c.plan(now)[0]["title"] == FUTURE[-1]["title"]                       # newest first
    c = cloud_env(monkeypatch, [(now - 9000, stories.caption(FUTURE[-1])), (now - 20000, stories.caption(FUTURE[-3]))])
    assert c.plan(now)[0]["title"] == FUTURE[-2]["title"]
    c = cloud_env(monkeypatch, [(now - 9000 - i * 7200, stories.caption(s)) for i, s in enumerate(FUTURE)])
    assert c.plan(now)[0] is None and "No fresh episode" in c.plan(now)[1]       # the older past-tense stories are never used instead


def test_news_and_predictions_take_turns_and_old_news_is_dropped(monkeypatch):
    now = time.time()
    n = dict(FUTURE[0], title="N", hook="Chatbots gave in to people.", format="news", news=NEWS_ITEM, written=now - 100, rules=2)
    old = dict(n, title="Old", hook="Old news.", written=now - 4 * 86400)
    c = cloud_env(monkeypatch, [(now - 9000, stories.caption(FUTURE[0]))])
    monkeypatch.setattr(c, "all_episodes", lambda: SEEDS + fresh() + [n, old])
    assert c.plan(now)[0]["title"] == "N" and "Old" not in [e["title"] for e in c.ready([], now)]
    assert "Weak" not in [e["title"] for e in (monkeypatch.setattr(c, "all_episodes", lambda: [dict(n, title="Weak", rules=1)]), c.ready([], now))[1]]
    monkeypatch.setattr(c, "all_episodes", lambda: SEEDS + fresh() + [n, old])
    c.account_posts = lambda: [(now - 9000, stories.caption(n))]
    assert c.plan(now)[0]["format"] == "future"


def test_account_posts_reads_more_than_one_page(monkeypatch):
    from futureverse import cloud
    monkeypatch.setenv("IG_USER_ID", "1"); monkeypatch.setenv("IG_ACCESS_TOKEN", "t" * 12)
    row = {"timestamp": "2026-12-29T01:00:00+0000", "caption": "x"}
    pages = {None: {"data": [row], "paging": {"next": "u", "cursors": {"after": "A"}}}, "A": {"data": [row], "paging": {"cursors": {"after": "B"}}}}
    monkeypatch.setattr(instagram, "_call", lambda m, p, a, params: pages[params.get("after")])
    assert len(cloud.account_posts()) == 2


def test_cloud_respects_switch_spacing_and_limits(monkeypatch):
    now = time.time()
    c = cloud_env(monkeypatch, [(now - 600, "x")]); assert "Too soon" in c.plan(now)[1]
    c = cloud_env(monkeypatch, [(now - 7000 - i * 60, "x") for i in range(24)]); assert "24 posts" in c.plan(now)[1]
    assert 79000 < c.wait_seconds(now) or c.wait_seconds(now) == 7200
    c = cloud_env(monkeypatch, [], (50, 50)); assert "limit" in c.plan(now)[1]
    monkeypatch.setenv("FUTUREVERSE_CLOUD", "off"); assert "switched off" in c.plan(now)[1]
    monkeypatch.setenv("FUTUREVERSE_CLOUD", "on"); monkeypatch.delenv("IG_ACCESS_TOKEN"); assert "not set" in c.plan(now)[1]


def test_cloud_hourly_pace_and_when_the_chain_stops(monkeypatch):
    now = time.time()
    c = cloud_env(monkeypatch, [(now - 1200, stories.caption(FUTURE[-1]))])
    assert 2000 < c.wait_seconds(now) < 2200 and "Too soon" in c.plan(now)[1]      # an hour apart, started five minutes early
    c = cloud_env(monkeypatch, [(now - 3350, stories.caption(FUTURE[-1]))])
    assert c.wait_seconds(now) == 60 and c.plan(now)[0]["title"] == FUTURE[-2]["title"]
    c = cloud_env(monkeypatch, [(now - 99999 - i, stories.caption(s)) for i, s in enumerate(FUTURE)])
    assert c.wait_seconds(now) == 1800                                             # nothing waiting: look again after the writer has run
    monkeypatch.setenv("FUTUREVERSE_CLOUD", "off"); assert c.wait_seconds(now) == 0


def test_cloud_planning_needs_no_installed_packages():
    import subprocess, sys
    code = ("import sys; sys.modules['numpy'] = None; sys.modules['cv2'] = None; sys.modules['soundfile'] = None\n"
            "import os; os.environ['FUTUREVERSE_CLOUD'] = 'on'; os.environ['IG_USER_ID'] = '1'; os.environ['IG_ACCESS_TOKEN'] = 'x'\n"
            "from futureverse import cloud, instagram\n"
            "cloud.account_posts = lambda: []; instagram.limit = lambda: (0, 50); cloud.FRESH = {'news': 9e9, 'future': 9e9}\n"
            "print(cloud.plan()[0]['title'], cloud.wait_seconds())")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.split()[-1] == "60", out.stderr[-400:]


# ---- cloud story writer (free AI services, only with a key in the repository secrets)
def short(e, **kw):
    """An episode as the model would answer it: the short shape, without Hindi and without the introduction."""
    keys = ("shot", "visual", "camera", "action", "lighting", "sfx")
    return {"title": e["title"], "premise": e["premise"], "tags": e["tags"], "scenes": [{**{k: s[k] for k in keys}, "text": s["lines"][0]["text"]} for s in e["scenes"]], **kw}


HINDI = {s["lines"][0]["text"]: s["lines"][0]["hi"] for e in FUTURE for s in e["scenes"]}


def writer_env(mp, tmp_path, answers, have=None, unsupported=(), items=()):
    from futureverse import news, writer
    mp.setattr(stories, "all_episodes", lambda: list(SEEDS[:10]))
    mp.setattr(writer, "AUTO", tmp_path / "auto.json")
    mp.setattr(writer, "waiting", lambda: have or {"news": 99, "future": 0})
    mp.setattr(news, "headlines", lambda used=(), now=None: list(items))
    mp.setattr(writer, "PAUSE", lambda seconds: None)
    mp.setattr(writer, "models", lambda p: {"gemini": ["gemini-9-flash"], "groq": ["gpt-oss-120b"]}[p])
    it, calls = iter(answers), []

    def ask(provider, model, prompt, temperature=1.0, system=""):
        if "translator" in system:
            said = re.findall(r"^\d+\. (.*)$", prompt, re.M)
            return {"hi": [HINDI.get(t, "आगे क्या होगा, यह मशीनें तय करेंगी।") for t in said]}
        if "fact checker" in system:
            return {"unsupported": list(unsupported)}
        calls.append(provider); a = next(it)
        if isinstance(a, Exception):
            raise a
        return a
    mp.setattr(writer, "ask", ask)
    return writer, calls


def test_writer_does_nothing_without_a_key_or_when_enough_wait(monkeypatch, tmp_path):
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    w, calls = writer_env(monkeypatch, tmp_path, [])
    assert w.write(3) == 0 and not calls
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    w, calls = writer_env(monkeypatch, tmp_path, [], have={"news": 99, "future": 99})
    assert w.write(3) == 0 and not calls and not (tmp_path / "auto.json").exists()


def test_writer_keeps_only_predictions_told_as_the_future(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.setenv("GROQ_API_KEY", "k")
    past = short(FUTURE[0]); past["scenes"][3]["text"] = "The machine was already inside the hospital."
    w, calls = writer_env(monkeypatch, tmp_path, [RuntimeError("HTTP 429 quota"), {"title": "broken"}, past, short(FUTURE[0])])
    assert w.write(1) == 0 and calls == ["gemini", "groq", "groq", "groq"]           # gemini down, wrong shape, told as the past, then good
    e = json.loads((tmp_path / "auto.json").read_text())[0]
    intro = e["scenes"][1]["lines"][0]
    assert e["format"] == "future" and not stories.validate(e) and "AI" in intro["text"] and "एआई" in intro["hi"] and not w.tense_problems(e, hindi=True)
    assert "FUTURE TENSE" in w.future_prompt([], SEEDS[:10], "x") and "title already used" in w.problems_with(dict(e), [e])


def news_answer(**kw):
    said = ["AI chatbots gave up the truth.", "INTRO", "Researchers tested 12 chatbots with real questions about safety.", "Many of them first gave a correct answer.", "Then the user disagreed three times, and they changed it.",
            "Soon, machines will agree with everything you say.", "And you will not know when we are only being polite."]
    return {**short(FUTURE[1], title="They Gave In", premise="A study tested how chatbots react when people push back."), "scenes": [{**s, "text": t} for s, t in zip(short(FUTURE[1])["scenes"], said)], **kw}


def test_news_must_be_supported_by_its_source(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    have = {"news": 0, "future": 99}
    invented = news_answer(); invented["scenes"][2] = {**invented["scenes"][2], "text": "Researchers tested 500 chatbots."}
    w, calls = writer_env(monkeypatch, tmp_path, [invented, news_answer()], have, items=[NEWS_ITEM])
    assert w.write(1) == 0 and len(calls) == 2                                       # an invented number is refused, the honest version is kept
    e = json.loads((tmp_path / "auto.json").read_text())[0]
    assert e["news"]["url"] == NEWS_ITEM["url"] and "summary" not in e["news"] and e["format"] == "news"
    cap = stories.caption(e)
    assert cap.startswith(e["hook"]) and "Source: TechCrunch" in cap and NEWS_ITEM["url"] in cap and cap.count("#") <= 5
    (tmp_path / "auto.json").unlink()
    w, calls = writer_env(monkeypatch, tmp_path, [news_answer()] * 4, have, unsupported=["2: made up"], items=[NEWS_ITEM])
    assert w.write(1) == 1 and not (tmp_path / "auto.json").exists()                 # the fact check says no every time


def test_hindi_amounts_and_labels_are_checked(monkeypatch):
    from futureverse import writer
    story = {"format": "news", "scenes": [{"lines": [{"speaker": "FV-C00", "text": "$6.3 billion was stolen from the exchange."}]}]}
    for hi, good in (("छह सौ तीन करोड़ रुपये की चोरी हुई।", False), ("नैरेटर: छह दशमलव तीन बिलियन डॉलर चोरी हुए।", False), ("एक्सचेंज से छह दशमलव तीन बिलियन डॉलर चोरी हुए।", True)):
        story["scenes"][0]["lines"][0].pop("hi", None)
        monkeypatch.setattr(writer, "ask", lambda *a, **k: {"hi": [hi]})
        assert (writer.add_hindi("groq", "m", story) == []) is good, hi
    label = json.loads(json.dumps(FUTURE[0])); label["scenes"][5]["lines"][0]["text"] = "Future: machines will win"
    assert writer.tense_problems(label)


def test_starter_predictions_are_valid():
    from futureverse import writer
    assert len(FUTURE) == 8
    for e in FUTURE:
        assert not stories.validate(e) and not stories.weak_hook(e["hook"]) and not writer.tense_problems(e) and not writer.tense_problems(e, hindi=True), e["title"]
        assert "prediction" in stories.caption(e) and stories.caption(e).count("#") <= 5
    assert writer.tense_problems(dict(SEEDS[-1], format="future")) and not writer.FUTURE_HI.search("वह आगे चला।") and writer.PAST_HI.search("सब खत्म हो गया।")


def test_news_feed_is_read_filtered_and_ranked(monkeypatch, tmp_path):
    import importlib
    from email.utils import formatdate
    from futureverse import costguard, news
    news = importlib.reload(news)
    assert all(costguard.urlsplit(u).hostname in costguard.FREE_HOSTS for u in news.FEEDS.values())
    now = time.time()
    row = lambda t, d, age: f"<item><title>{t}</title><link>https://a.b/{abs(hash(t))}</link><description>&lt;p&gt;{d}&lt;/p&gt;</description><pubDate>{formatdate(now - age)}</pubDate></item>"
    long = "A long enough description of what happened, with the details of it all."
    raw = ("<rss><channel>" + row("Robot company opens an office", long, 60) + row("Humanoid robots replace workers for the first time", long, 60) + row("AI used in war", long, 60)
           + row("Old AI warning", long, 9 * 86400) + row("Garden news", long, 60) + "</channel></rss>").encode()

    def fake(method, url, **k):
        if "techcrunch" not in url:
            raise ApiError("down")
        return raw, 200, {}
    monkeypatch.setattr(news, "request", fake)
    got = news.headlines(now=now)
    assert [i["title"] for i in got] == ["Humanoid robots replace workers for the first time", "Robot company opens an office"] and "<p>" not in got[0]["summary"]
    assert len(news.headlines({got[0]["url"]}, now)) == 1


def test_writer_picks_text_models_newest_first(monkeypatch):
    from futureverse import writer
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    listing = {"data": [{"id": "models/" + n} for n in ("gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-3.8-flash-image", "gemini-4-pro", "text-embedding-9")]}
    monkeypatch.setattr(writer, "request", lambda *a, **k: (listing, 200, {}))
    assert writer.models("gemini") == ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.8-flash-lite"]


def test_writer_waits_when_a_free_plan_says_slow_down(monkeypatch):
    from futureverse import writer
    monkeypatch.setenv("GROQ_API_KEY", "k")
    waits, sent = [], []
    monkeypatch.setattr(writer, "PAUSE", waits.append)

    def fake(method, url, **k):
        sent.append(dict(k["body"]))
        if len(sent) == 1:
            raise ApiError("HTTP 429: Rate limit reached. Please try again in 6.465s.", 429)
        if len(sent) == 2:
            raise ApiError("HTTP 400: unknown field reasoning_effort", 400)
        return {"choices": [{"message": {"content": '{"title": "x"}'}}]}, 200, {}
    monkeypatch.setattr(writer, "request", fake)
    assert writer.ask("groq", "openai/gpt-oss-120b", "p") == {"title": "x"}
    monkeypatch.setattr(writer, "request", lambda *a, **k: ({"choices": [{"message": {"content": '[{"title": "cut off'}}]}, 200, {}))
    assert writer.ask("groq", "llama", "p") is None
    assert waits == [8.465] and "reasoning_effort" in sent[0] and "reasoning_effort" not in sent[2] and sent[0]["max_tokens"] == 3000


def test_writer_repairs_small_slips_instead_of_rejecting(monkeypatch):
    from futureverse import writer
    story = json.loads(json.dumps(SEEDS[15]))
    for sc in story["scenes"]:
        sc["characters"] = ["FV-C01", "FV-C06", "nobody"]; sc["sfx"] = "kazoo"; del sc["expression"]
    fixed = writer.tidy([story])
    assert [sc["characters"] for sc in fixed["scenes"]] == [["FV-C01"]] * 3 + [[]] * (len(fixed["scenes"]) - 3)
    assert writer.problems_with(fixed, SEEDS[:10]) == []
    assert writer.problems_with("nonsense", SEEDS[:10]) == ["not a JSON object"]


def test_writer_adds_hindi_in_a_second_step_and_rejects_bad_hindi(monkeypatch):
    from futureverse import writer
    story = json.loads(json.dumps(SEEDS[15])); want = [line.pop("hi") for sc in story["scenes"] for line in sc["lines"]]
    seen = {}

    def ok(provider, model, prompt, temperature=1.0, system=""):
        seen.update(t=temperature, prompt=prompt); return {"hi": want}
    monkeypatch.setattr(writer, "ask", ok)
    assert writer.add_hindi("groq", "m", story) == [] and seen["t"] == 0.2 and "1. [" in seen["prompt"]
    assert [line["hi"] for sc in story["scenes"] for line in sc["lines"]] == want and not stories.validate(story)
    for bad in (want[:-1], ["LATTICE बंद है"] + want[1:], ["७ दिन बाद"] + want[1:], ["हाँ"] + want[1:], "nonsense"):
        monkeypatch.setattr(writer, "ask", lambda *a, **k: {"hi": bad})
        assert writer.add_hindi("groq", "m", json.loads(json.dumps(story)))



# ---- real photos from ComfyUI on a processor
def test_photo_graph_is_filled_and_prompt_leads_with_the_subject():
    from futureverse import comfy, photo
    from futureverse.kaggle import prompt as kaggle_prompt
    g = comfy.graph("keyframe_cpu.json", prompt="p", negative="n", seed=5)
    assert not [v for n in g.values() for v in n["inputs"].values() if isinstance(v, str) and "{{" in v]
    assert g["1"]["inputs"]["ckpt_name"].startswith("Realistic_Vision") and g["8"]["inputs"]["seed"] == 5 and g["7"]["inputs"]["height"] % 8 == 0
    scene = next(sc for sc in SEEDS[0]["scenes"] if sc["characters"])
    p = photo.prompt(scene)
    assert p.startswith("RAW photo of a ") and scene["visual"].strip(". ") in p and "fully dressed in" in p and photo.GATE in __import__("futureverse.cloud").cloud.GATES.values()
    kael = {**scene, "characters": ["FV-C05"]}; mira = {**scene, "characters": ["FV-C01"]}; empty = {**scene, "characters": []}
    assert photo.negative(kael).startswith("(woman:1.4), girl") and "(man:1.4)" in photo.prompt(kael) and "masculine face" in photo.prompt(kael) and "(woman:1.4)" in photo.prompt(mira) and "skin" not in photo.prompt(empty)
    assert "(man:" not in kaggle_prompt(kael) and photo.negative(mira).startswith("man, beard") and photo.negative({**empty, "visual": "a fresh weld on a hull plate"}).startswith("face, portrait") and photo.negative({**empty, "visual": "a child's hand on glass"}).startswith("nsfw")
    assert all("nsfw" in photo.negative(x) for x in (kael, mira, empty)) and photo.prompt(empty).startswith("RAW photo, science")


def test_photo_camera_moves_never_show_an_edge(tmp_path):
    import cv2, numpy as np
    from futureverse import photo
    still = tmp_path / "k.png"
    cv2.imwrite(str(still), np.full((912, 512, 3), 200, np.uint8))
    for move in ("slow push in", "slow pull back", "locked off", "slow drift right", "slow track left", "slow crane up", "slow descend", "slow arc left"):
        out = photo.film(still, tmp_path / "c.mp4", .5, move)
        cap = cv2.VideoCapture(str(out))
        frames = [f for ok, f in iter(cap.read, (False, None))]
        assert frames[0].shape == (1920, 1080, 3) and len(frames) == 15, move
        assert min(int(f[[0, -1]].min()) for f in frames) > 150 and min(int(f[:, [0, -1]].min()) for f in frames) > 150, move   # a black edge would read near 0


def test_cloud_falls_back_to_the_storyboard_when_photos_fail(monkeypatch, capsys):
    from futureverse import cloud, pipeline
    asked = []

    def render(rid, backend):
        asked.append(backend)
        if backend == "photo":
            raise RuntimeError("ComfyUI is not running")
        return {"score": 90}
    monkeypatch.setattr(pipeline, "render", render)
    save_local({"cloud_backend": "previz"})
    assert cloud.render("x") == ({"score": 90}, "previz") and asked == ["previz"]
    save_local({"cloud_backend": "photo"}); asked.clear()
    assert cloud.render("x") == ({"score": 90}, "previz") and asked == ["photo", "previz"] and "storyboard film instead" in capsys.readouterr().out


def test_photo_films_start_early_enough_to_post_on_the_hour(monkeypatch):
    from futureverse import cloud
    monkeypatch.setenv("FUTUREVERSE_CLOUD", "on"); monkeypatch.setenv("IG_USER_ID", "1"); monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    now = 1_800_000_000
    monkeypatch.setattr(cloud, "all_episodes", lambda: [dict(FUTURE[0], written=now, rules=2)])
    save_local({"cloud_backend": "previz", "natural_voice": {"on": False}})
    monkeypatch.setattr(cloud, "account_posts", lambda: [(now - 1300, "x")]); monkeypatch.setattr(instagram, "limit", lambda: (0, 100))
    assert cloud.wait_seconds(now) == 3600 - 300 - 1300 and cloud.plan(now)[1] == "Too soon after the last post"     # storyboard: start 5 minutes before the hour
    save_local({"cloud_backend": "photo", "natural_voice": {"on": False}})
    assert cloud.wait_seconds(now) == 60 and cloud.plan(now)[0]                                                      # photos: start 40 minutes before
    monkeypatch.setattr(cloud, "account_posts", lambda: [(now - 300, "x")])
    assert cloud.wait_seconds(now) == 3600 - 2400 - 300 and cloud.plan(now)[1] == "Too soon after the last post"
    save_local({"cloud_backend": "photo", "natural_voice": {"on": True, "lead_s": 780}})
    assert cloud.wait_seconds(now) == 3600 - 2400 - 780 - 300                                                        # the natural voice needs its own head start


def test_kaggle_job_is_complete_and_the_kernel_holds_no_secrets(monkeypatch):
    from futureverse import kaggle
    work = kaggle.job(SEEDS[0])
    assert len(work["clips"]) == len(SEEDS[0]["scenes"]) and work["width"] % 32 == 0 and work["height"] % 32 == 0 and (work["clips"][0]["frames"] - 1) % 4 == 0
    assert SEEDS[0]["scenes"][0]["visual"].strip(". ") in work["clips"][0]["prompt"] and "camera:" in work["clips"][0]["prompt"] and len(kaggle.job(SEEDS[0], only=1)["clips"]) == 1
    src = (ROOT / "futureverse/kaggle_kernel.py").read_text()
    compile(src.replace("__JOB__", json.dumps(work).replace("'''", "' ' '")), "kernel", "exec")
    assert "KAGGLE_KEY" not in src and "IG_ACCESS" not in src and "/kaggle/working/out" in src
    monkeypatch.setenv("KAGGLE_USERNAME", "REPLACE_ME"); monkeypatch.setenv("KAGGLE_KEY", "REPLACE_ME")
    with pytest.raises(RuntimeError, match="placeholder"):
        kaggle._env()
    monkeypatch.setenv("KAGGLE_USERNAME", "someone"); monkeypatch.setenv("KAGGLE_KEY", "KGAT_abc")
    assert kaggle._env()[1]["KAGGLE_API_TOKEN"] == "KGAT_abc"



# ---- natural voice
FAKE_VOICE = '''
import json, sys, numpy as np, soundfile as sf
job = json.load(open(sys.argv[1], encoding="utf-8"))
for n, line in enumerate(job["lines"]):
    if "SKIP" in line["text"] or (line["text"].startswith("Once") and job["attempt"] == 0):
        continue
    sec = max(.5, .08 * len(line["text"]))
    sf.write(line["out"], .3 * np.sin(np.arange(int(sec * 24000)) * .05), 24000)
json.dump({"lines": {}}, open(job["report"], "w"))
'''


def test_natural_voice_is_all_or_nothing_and_off_by_default(tmp_path, monkeypatch):
    import sys, soundfile as sf
    from pathlib import Path
    from futureverse import voice
    story = {"title": "T", "scenes": [{"lines": [{"speaker": "FV-C00", "text": "Once there was a quiet lighthouse.", "hi": "एक शांत प्रकाशस्तंभ था।"}, {"speaker": "FV-C03", "text": "I kept it burning.", "hi": "मैंने उसे जलाए रखा।", "urgent": True}]},
                                      {"lines": [{"speaker": "FV-C00", "text": "Nobody came."}]}]}
    script = tmp_path / "fake.py"; script.write_text(FAKE_VOICE)
    monkeypatch.setattr(voice, "SCRIPT", script)
    a = tmp_path / "a"; a.mkdir()
    assert voice.prepare(story, a, {"on": False}) == 0 and not list(a.glob("*.wav"))       # switched off
    on = {"on": True, "reference": "builtin", "engine": "chatterbox", "tries": 3}
    monkeypatch.setattr(voice, "_python", lambda: Path("/nonexistent/python"))
    assert voice.prepare(story, a, on) == 0                                                 # not installed: the standard voice is used
    monkeypatch.setattr(voice, "_python", lambda: Path(sys.executable))
    assert voice.prepare(story, a, on) == 3
    files = sorted(f.name for f in a.glob("voice_hi_*.wav"))
    assert files == ["voice_hi_0_0.wav", "voice_hi_0_1.wav", "voice_hi_1_0.wav"] and sf.info(a / files[0]).samplerate == 48000 and not list(a.glob("*.nat.wav"))
    job = json.loads((a / "voice_job.json").read_text(encoding="utf-8"))
    assert job["lines"] and all(x["language"] in ("hi", "en") and "।" not in x["text"] for x in job["lines"])
    b = tmp_path / "b"; b.mkdir()
    story["scenes"][1]["lines"][0]["text"] = "SKIP this one."
    assert voice.prepare(story, b, on) == 0 and not list(b.glob("*.wav"))                   # one line failed every try: nothing is kept
    rep = json.loads((b / "voice_report.json").read_text(encoding="utf-8"))
    assert [r["good"] for r in rep] == [True, True, False] and rep[2]["tries"] == 3
    c = tmp_path / "c"; c.mkdir()
    assert voice.prepare(story, c, on, keep=True) == 2 and len(list(c.glob("voice_hi_*.wav"))) == 2      # the test keeps what was made
    heard = iter([0.4, 0.9, 0.95, 0.9])
    monkeypatch.setattr(voice, "_match", lambda x, lang: next(heard))
    story["scenes"][1]["lines"][0]["text"] = "Nobody came."
    d = tmp_path / "d"; d.mkdir()
    assert voice.prepare(story, d, on) == 3                                                 # a line whose words were heard wrongly is spoken again
    assert max(r["tries"] for r in json.loads((d / "voice_report.json").read_text(encoding="utf-8"))) == 2
    assert voice._sound("एक शांत प्रकाशस्तंभ था", 2.0) and not voice._sound("एक शांत प्रकाशस्तंभ था", 30) and not voice._sound("...", 1)


def test_voxcpm_gets_one_written_voice_per_character(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    from futureverse import voice
    assert voice._engine is None and callable(voice.engine) and callable(voice._voice_engine)      # the standard voice's engine must not be overwritten by another name
    story = {"title": "T", "scenes": [{"lines": [{"speaker": "FV-C00", "text": "A quiet lighthouse stood there."}, {"speaker": "FV-C01", "text": "I kept it burning.", "urgent": True},
                                                  {"speaker": "FV-C00", "text": "Nobody came."}]}]}
    script = tmp_path / "fake.py"; script.write_text(FAKE_VOICE)
    monkeypatch.setattr(voice, "SCRIPT_VOX", script)
    monkeypatch.setattr(voice, "_python", lambda: Path(sys.executable))
    a = tmp_path / "a"; a.mkdir()
    assert voice.prepare(story, a, {"on": True, "reference": "builtin", "engine": "voxcpm"}) == 3
    lines = json.loads((a / "voice_job.json").read_text(encoding="utf-8"))["lines"]
    assert lines[0]["ref_file"] == lines[2]["ref_file"] != lines[1]["ref_file"] and lines[0]["speaker_no"] != lines[1]["speaker_no"]
    assert "woman" in lines[1]["design"] and "urgent" in lines[1]["design"] and "young woman" in lines[0]["design"]
    assert lines[0]["voice_seed"] == lines[2]["voice_seed"] == 2024 and lines[1]["voice_seed"] is None


def test_jobs_on_github_get_a_name_for_their_commits(monkeypatch):
    import subprocess
    from futureverse import config
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda a, **k: calls.append(a))
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    config.git_identity()
    assert calls == []                                   # never touches a developer's own git settings
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    config.git_identity()
    assert [c[3:5] for c in calls] == [["config", "user.name"], ["config", "user.email"]]


def test_trending_audio_is_only_read(monkeypatch):
    from futureverse import instagram
    monkeypatch.setenv("IG_USER_ID", "1"); monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    seen = []
    monkeypatch.setattr(instagram, "_call", lambda method, path, action, **kw: seen.append((method, path, kw)) or {"audio": [{"title": "x"}], "paging": {}})
    assert instagram.trending("music") == [{"title": "x"}]
    assert seen == [("GET", "ig_audio", {"params": {"audio_type": "music", "user_id": "1"}})]


def upload_env(monkeypatch, private_home, uploads, statuses):
    """uploads: what the upload server does on each try (None = accepts, or an ApiError). statuses: what each container reports when asked."""
    monkeypatch.setenv("IG_USER_ID", "1"); monkeypatch.setenv("IG_ACCESS_TOKEN", "t" * 12)
    made, slept = [], []
    def call(method, path, action, **kw):
        if action == "create container":
            made.append(f"box{len(made) + 1}"); return {"id": made[-1]}
        return {"status_code": statuses[path].pop(0) if len(statuses[path]) > 1 else statuses[path][0]}
    def req(method, url, **kw):
        err = uploads.pop(0)
        if err:
            raise err
        return {"success": True}, 200, {}
    monkeypatch.setattr(instagram, "_call", call); monkeypatch.setattr(instagram, "request", req)
    monkeypatch.setattr(instagram.time, "sleep", slept.append)
    f = private_home / "v.mp4"; f.write_bytes(b"123")
    return f, made, slept


FALSE_ALARM = lambda: ApiError("HTTP 400: {'debug_info': {'retriable': False, 'type': 'ProcessingFailedError', 'message': 'Request processing failed'}}", 400, {}, definite=True)


def test_upload_false_alarm_is_checked_instead_of_giving_up(monkeypatch, private_home):
    f, made, slept = upload_env(monkeypatch, private_home, [FALSE_ALARM()], {"box1": ["IN_PROGRESS", "FINISHED"]})
    assert instagram.deliver(f, "c") == "box1" and made == ["box1"]          # the same container: Instagram had the film all along


def test_upload_is_sent_again_only_into_a_new_container(monkeypatch, private_home):
    f, made, slept = upload_env(monkeypatch, private_home, [FALSE_ALARM(), None], {"box1": ["IN_PROGRESS"], "box2": ["FINISHED"]})
    assert instagram.deliver(f, "c") == "box2" and made == ["box1", "box2"] and 90 in slept
    f, made, slept = upload_env(monkeypatch, private_home, [FALSE_ALARM()] * 3, {f"box{i}": ["IN_PROGRESS"] for i in (1, 2, 3)})
    with pytest.raises(ApiError):
        instagram.deliver(f, "c")
    assert made == ["box1", "box2", "box3"]                                   # three tries, then the run fails and backs off as before


def test_a_real_refusal_is_not_tried_again(monkeypatch, private_home):
    f, made, slept = upload_env(monkeypatch, private_home, [ApiError("HTTP 401: {'error': {'code': 190}}", 401, {}, definite=True)], {})
    with pytest.raises(ApiError):
        instagram.deliver(f, "c")
    assert made == ["box1"] and slept == []


def test_trends_keep_safe_tech_ideas_and_survive_a_dead_source(monkeypatch):
    from futureverse import trends
    from futureverse.net import ApiError
    hn = {"hits": [{"title": "Show HN: A solar-powered robot that waters the desert"}, {"title": "Court sues company over crash"},
                   {"title": "New battery lasts ten years - Example Site"}, {"title": "My cat photos"}]}
    rss = b"<rss><channel><item><title>IPL final score</title></item><item><title>ISRO moon rocket launch</title></item></channel></rss>"

    def fake(method, url, **kw):
        if "algolia" in url:
            return hn, 200, {}
        return rss, 200, {}
    monkeypatch.setattr(trends, "request", fake)
    got = trends.topics()
    assert "A solar-powered robot that waters the desert" in got and "New battery lasts ten years" in got
    assert "ISRO moon rocket launch" in got
    assert not any("sues" in t or "crash" in t.lower() or "IPL" in t for t in got)

    def dead(method, url, **kw):
        raise ApiError("down")
    monkeypatch.setattr(trends, "request", dead)
    assert trends.topics() == [] and trends.pick() is None


def test_weak_hooks_are_refused_and_the_caption_asks_for_a_send():
    from futureverse import stories
    assert stories.weak_hook("What keeps a border post alive when the road ends?")
    assert stories.weak_hook("Why did the mountain radio shut down?") and stories.weak_hook("Who kept the mine's secret for a century?")
    assert stories.weak_hook("Imagine a ship that never lands")
    assert stories.weak_hook("one two three four five six seven eight nine ten eleven twelve thirteen")
    assert not stories.weak_hook("The last human just stopped answering.")
    cap = stories.caption({"title": "T", "hook": "The last human just stopped answering.", "premise": "P", "tags": ["a b", "c", "d"]})
    assert cap.startswith("The last human just stopped answering.") and "Send this" in cap or "Tell me below" in cap
    assert cap.count("#") <= 5 and "made with AI" in cap


def test_trend_hosts_are_on_the_free_list():
    from futureverse import costguard
    assert "hn.algolia.com" in costguard.FREE_HOSTS and "trends.google.com" in costguard.FREE_HOSTS


def test_narrator_speaks_in_the_owners_voice_only_with_a_good_sample(tmp_path, monkeypatch):
    import base64, numpy as np, soundfile as sf
    from futureverse import voice
    assert voice.own_voice(tmp_path) is None
    sf.write(tmp_path / "s.wav", np.sin(np.arange(8000 * 4) / 20) * .3, 8000)
    monkeypatch.setenv("VOICE_SAMPLE", base64.b64encode((tmp_path / "s.wav").read_bytes()).decode())
    out = voice.own_voice(tmp_path)
    assert out.name == "vox_ref_FV-C00.wav" and sf.info(out).samplerate == 24000 and not (tmp_path / "own_voice.in").exists()
    monkeypatch.setenv("VOICE_SAMPLE", "not a recording")
    assert voice.own_voice(tmp_path) is None and not out.exists()


def test_facebook_finds_the_linked_page_and_never_raises(monkeypatch, tmp_path):
    from futureverse import facebook
    monkeypatch.setenv("IG_USER_ID", "111"); monkeypatch.setenv("IG_ACCESS_TOKEN", "tok")
    calls = []

    def fake(method, url, **kw):
        calls.append((method, url, kw.get("form")))
        if url.endswith("/me/accounts"):
            return {"data": [{"id": "9", "name": "Other", "access_token": "a", "instagram_business_account": {"id": "5"}},
                             {"id": "7", "name": "FV", "access_token": "ptok", "instagram_business_account": {"id": "111"}}]}, 200, {}
        if kw.get("form", {}).get("upload_phase") == "start":
            return {"video_id": "v1"}, 200, {}
        return {"success": True}, 200, {}
    monkeypatch.setattr(facebook, "request", fake)
    video = tmp_path / "a.mp4"; video.write_bytes(b"x")
    assert facebook.page()[:2] == ("7", "ptok")
    assert facebook.cross_post(video, "cap") is True
    assert calls[-1][2]["video_state"] == "PUBLISHED" and "/7/video_reels" in calls[-1][1]

    def refuse(*a, **k):
        raise facebook.ApiError("no permission", definite=True)
    monkeypatch.setattr(facebook, "request", refuse)
    assert facebook.cross_post(video, "cap") is False


def test_facebook_falls_back_to_the_page_in_settings_when_the_account_list_is_empty(monkeypatch):
    from futureverse import facebook
    monkeypatch.setenv("IG_USER_ID", "111"); monkeypatch.setenv("IG_ACCESS_TOKEN", "tok")

    def fake(method, url, **kw):
        if url.endswith("/me/accounts"):
            return {"data": []}, 200, {}
        return {"id": "1618967657957793", "name": "FV", "access_token": "ptok", "instagram_business_account": {"id": "111"}}, 200, {}
    monkeypatch.setattr(facebook, "request", fake)
    assert facebook.page() == ("1618967657957793", "ptok", "FV")

    def other(method, url, **kw):
        if url.endswith("/me/accounts"):
            return {"data": []}, 200, {}
        return {"id": "1", "name": "X", "access_token": "p", "instagram_business_account": {"id": "999"}}, 200, {}
    monkeypatch.setattr(facebook, "request", other)
    import pytest
    with pytest.raises(facebook.ApiError):
        facebook.page()


def test_photos_never_show_a_body():
    from futureverse import photo
    scene = {"characters": [], "shot": "wide", "visual": "a humanoid robot facing the camera", "expression": "", "lighting": "cold", "weather": ""}
    assert "humanoid" not in photo.prompt(scene) and any(p in photo.prompt(scene) for p in photo.PLACES) and "(nude:1.5)" in photo.negative(scene)
    assert "a dark tower" in photo.prompt({**scene, "visual": "a dark tower"}) and not any(photo.BODY.search(p) for p in photo.PLACES)
