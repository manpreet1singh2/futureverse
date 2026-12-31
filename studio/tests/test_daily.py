import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily


def fake_ok(method, url, **kw):
    if "status_code" in str(kw.get("params")):
        return {"status_code": "FINISHED"}
    return {"id": "123"}


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "content").mkdir()
        for i in (1, 2):
            (self.d / "content" / f"d0{i}-am.json").write_text(json.dumps(
                {"id": f"d0{i}-am", "slot": "am", "title": "t", "post_caption": "hi", "hashtags": ["ai", "#x"]}))
        ps = [mock.patch.object(daily, "CONTENT", self.d / "content"),
              mock.patch.object(daily, "STATE", self.d / "state.json")]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        self.v = self.d / "v.mp4"
        self.v.write_bytes(b"x")
        self.s = {"posted": {}, "pending": {}, "uncertain": {}}

    def test_pick_skips_posted(self):
        self.s["posted"]["d01-am"] = {}
        self.assertEqual(daily.pick("morning", self.s)["id"], "d02-am")
        self.assertIsNone(daily.pick("evening", self.s))

    def test_caption(self):
        c = daily.caption(daily.episodes("morning")[0])
        self.assertTrue(c.endswith("#ai #x"))
        self.assertIn("AI-generated", c)

    def test_caption_hook_and_tag_limit(self):
        ep = {"id": "x", "title": "T", "post_caption": "Short desc.\nThis video is AI-generated.",
              "scenes": [{"en": "Hook line."}],
              "hashtags": ["#AI", "#Future2027", "#FutureVerse", "#AIGenerated", "#Technology", "#Hindi", "#Robots"]}
        c = daily.caption(ep)
        self.assertTrue(c.startswith("Hook line.\n\nShort desc."))
        tags = [w for w in c.split() if w.startswith("#")]
        self.assertEqual(len(tags), 5)
        self.assertEqual(len({t.lower() for t in tags}), 5)
        self.assertLessEqual(len(c), 2200)

    def _fb(self, fail_finish=False):
        calls = []
        def fake(method, url, **kw):
            calls.append(url)
            if "rupload" in url:
                return {"success": True}
            if kw.get("form", {}).get("upload_phase") == "finish":
                if fail_finish:
                    raise RuntimeError("timeout")
                return {"success": True}
            return {"video_id": "v9"}
        return daily.Facebook("p", "t", h=fake), calls

    def test_facebook_once_and_independent(self):
        ep = daily.episodes("morning")[0]
        fb, calls = self._fb()
        self.assertEqual(daily.publish_facebook(ep, self.v, self.s, fb), "v9")
        with self.assertRaises(daily.Fatal):
            daily.publish_facebook(ep, self.v, self.s, fb)
        self.assertEqual(sum("video_reels" in c for c in calls), 2)
        # Instagram state untouched; episode still needs IG, and is done when only FB is enabled
        self.assertNotIn("d01-am", self.s["posted"])
        self.assertEqual(daily.pick("morning", self.s, ("ig", "fb"))["id"], "d01-am")
        self.assertEqual(daily.pick("morning", self.s, ("fb",))["id"], "d02-am")

    def test_facebook_unknown_outcome_blocks_retry(self):
        ep = daily.episodes("morning")[0]
        fb, _ = self._fb(fail_finish=True)
        with self.assertRaises(daily.Fatal):
            daily.publish_facebook(ep, self.v, self.s, fb)
        self.assertIn("d01-am", self.s["fb"]["uncertain"])
        self.assertEqual(daily.pick("morning", self.s, ("fb",))["id"], "d02-am")

    def test_ig_failure_does_not_repost_fb(self):
        ep = daily.episodes("morning")[0]
        fb, calls = self._fb()
        daily.publish_facebook(ep, self.v, self.s, fb)
        self.s["uncertain"]["d01-am"] = {}
        self.s["posted"]["d02-am"] = {}
        self.s["fb"]["posted"]["d02-am"] = {}
        self.assertIsNone(daily.pick("morning", self.s, ("ig", "fb")))

    def test_platforms(self):
        self.assertEqual(daily.platforms({"IG_USER_ID": "a", "IG_ACCESS_TOKEN": "b", "FB_PAGE_ID": "c", "FB_PAGE_TOKEN": "d"}), ["ig", "fb"])
        self.assertEqual(daily.platforms({"FB_PAGE_ID": "c", "FB_PAGE_TOKEN": "d"}), ["fb"])
        with self.assertRaises(daily.Fatal):
            daily.platforms({"FB_PAGE_ID": "c"})

    def test_publish_once(self):
        calls = []
        def fake(method, url, **kw):
            calls.append(url)
            return fake_ok(method, url, **kw)
        ep = daily.episodes("morning")[0]
        ig = daily.Instagram("u", "t", h=fake)
        self.assertEqual(daily.publish_episode(ep, self.v, {}, self.s, ig=ig), "123")
        self.assertIn("d01-am", json.loads(daily.STATE.read_text())["posted"])
        with self.assertRaises(daily.Fatal):
            daily.publish_episode(ep, self.v, {}, self.s, ig=ig)
        self.assertEqual(sum("media_publish" in c for c in calls), 1)

    def test_unknown_outcome_blocks_repost(self):
        def fake(method, url, **kw):
            if "media_publish" in url:
                raise RuntimeError("timeout")
            return fake_ok(method, url, **kw)
        ep = daily.episodes("morning")[0]
        with self.assertRaises(daily.Fatal):
            daily.publish_episode(ep, self.v, {}, self.s, ig=daily.Instagram("u", "t", h=fake))
        self.assertEqual(daily.pick("morning", self.s)["id"], "d02-am")

    def test_slot_key(self):
        from datetime import datetime
        self.assertEqual(daily.slot_key("evening", datetime(2027, 1, 2, 7)), "2027-01-01-evening")
        self.assertEqual(daily.slot_key("morning", datetime(2027, 1, 2, 12)), "2027-01-02-morning")
        self.assertEqual(daily.slot_key("morning", datetime(2027, 1, 2, 6, 7)), "2027-01-02-morning")
        self.assertEqual(daily.slot_key("evening", datetime(2027, 1, 2, 17, 7)), "2027-01-02-evening")
        self.assertEqual(daily.slot_key("evening", datetime(2027, 1, 3, 0, 30)), "2027-01-02-evening")

    def test_one_reel_per_slot_per_day(self):
        env = {"PUBLISH": "on", "IG_USER_ID": "a", "IG_ACCESS_TOKEN": "b"}
        (self.d / "out").mkdir()
        for i in (1, 2):
            (self.d / "out" / f"d0{i}-am.mp4").write_bytes(b"x")
        posted = []
        def publish(ep, video, env, state):
            posted.append(ep["id"])
            state["uncertain"][ep["id"]] = {}
            daily.save_state(state)
            raise daily.Fatal("unknown outcome")
        with mock.patch.multiple(daily, OUT=self.d / "out", WORK=self.d, load_env=lambda: env,
                                 publish_episode=publish, notify=lambda t: None):
            daily.main(["morning"])
            daily.main(["morning"])      # the retry must not move on to a second episode
        self.assertEqual(posted, ["d01-am"])

    def test_rejected_publish_can_be_retried(self):
        def fake(method, url, **kw):
            if "media_publish" in url:
                raise daily.Rejected("HTTP 400")
            return fake_ok(method, url, **kw)
        ep = daily.episodes("morning")[0]
        with self.assertRaises(daily.Rejected):
            daily.publish_episode(ep, self.v, {}, self.s, ig=daily.Instagram("u", "t", h=fake))
        self.assertEqual((self.s["uncertain"], self.s["pending"]), ({}, {}))

    def test_new_day_leaves_half_posted_episode(self):
        self.s["posted"]["d01-am"] = {}
        self.assertEqual(daily.pick("morning", self.s, ("ig", "fb"), fresh=True)["id"], "d02-am")

    def test_busy_ignores_shells_that_only_mention_a_build(self):
        listing = ("1 /bin/zsh -c pgrep -fl 'vitest|next build'\n2 node x/cli.js playwright test-server\n"
                   "3 node node_modules/.bin/next build\n")
        self.assertEqual(daily.busy(listing), ["3 node node_modules/.bin/next build"])

    def test_github_records_only_confirmed_platforms(self):
        ep = daily.episodes("morning")[0]
        with mock.patch.object(daily.github, "publish", return_value={"ig": "u"}):
            self.assertFalse(daily.publish_github(ep, self.v, self.s))
        with mock.patch.object(daily.github, "publish", return_value={"fb": "v"}) as again:
            self.assertTrue(daily.publish_github(ep, self.v, self.s))
        self.assertEqual(again.call_args.args[2], ["fb"])

    def test_lock_exclusive(self):
        with daily.lock(self.d / "l"):
            with self.assertRaises(daily.Fatal):
                with daily.lock(self.d / "l"):
                    pass

    def test_wait_idle_bounded(self):
        with mock.patch.object(daily, "busy", return_value=["1 next build"]):
            with self.assertRaises(daily.Fatal):
                daily.wait_idle(tries=2, pause=0, sleep=lambda s: None)


if __name__ == "__main__":
    unittest.main()
