import copy, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ci_write as w

HI = ["यह एक संभावित भविष्य की झलक है, जो सच हो सकती है", "मैं तुम्हें आने वाला कल दिखाने आया हूँ", "शायद कल तुम्हारा सहायक सब कुछ सँभाल सकता है"]


def scene(i, tag="robot"):
    return {"hi": f"{HI[i % 3]} संख्या {'एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह'.split()[i % 13]}", "en": "A possible future line.", "mood": "calm",
            "label": "", "tag": tag, "prompt": "robot arm in a bright workshop"}


def episode(n, tag="robot"):
    return {"title": f"Possible Day {n}", "post_caption": "A possible future and one simple tip to try.", "hashtags": ["#AI", "#Hindi", "#Tech"],
            "scenes": [dict(scene(i, tag), hi=f"नया विचार नंबर {n} और भाग {i} संभव है") for i in range(12)]}


class T(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        (d / "content").mkdir()
        (d / "clips.json").write_text(json.dumps([{"tag": "robot"}, {"tag": "city_day"}]))
        old = {"id": "d01-am", "day": 1, "slot": "morning", "title": "t", "post_caption": "c" * 30, "hashtags": [],
               "scenes": [{"hi": "पुराना शुरुआती वाक्य यहाँ है", "en": "x", "mood": "calm", "label": "", "visual": {"type": "clip", "tag": "robot", "prompt": "p" * 12}}]}
        (d / "content" / "d01-am.json").write_text(json.dumps(old, ensure_ascii=False))
        for p in (mock.patch.object(w, "CONTENT", d / "content"), mock.patch.object(w, "CLIPS", d / "clips.json"), mock.patch.object(w, "STATE", d / "state.json")):
            p.start(); self.addCleanup(p.stop)
        self.d = d

    def check(self, ep, hooks=()):
        return w.validate(w.flatten(ep), w.tags(), set(hooks))

    def test_valid(self):
        self.assertEqual(self.check(episode(1)), [])

    def test_rejections(self):
        def bad(f):
            e = episode(1); f(e); self.assertTrue(self.check(e), f)
        bad(lambda e: e["scenes"].pop(0) and [e["scenes"].pop() for _ in range(3)])        # too few scenes
        bad(lambda e: e["scenes"][2].update(hi="This is English only text here"))
        bad(lambda e: e["scenes"][2].update(tag="unicorn"))
        bad(lambda e: e["scenes"][2].update(hi="मैं रोज़ काम करती हूँ और सीखती हूँ"))
        bad(lambda e: e["scenes"][2].update(en="Tesla will change this"))
        bad(lambda e: e["scenes"][2].update(mood="happy"))
        bad(lambda e: e["scenes"][2].update(hi=" ".join(["शब्द"] * 200)))
        bad(lambda e: e["scenes"][2].update(en="This will definitely happen"))
        e = episode(1)
        self.assertIn("duplicate hook", self.check(e, {w.norm(e["scenes"][0]["hi"])}))

    def test_generate_and_write(self):
        replies = [json.dumps({"episodes": [episode(1), episode(2), dict(episode(3), scenes=[])]})]
        good = w.generate([lambda t: replies.pop(0) if replies else "{}"], days=1, attempts=1)
        self.assertEqual(len(good), 2)
        ids = w.write(good)
        self.assertEqual(ids, ["d02-am", "d02-pm"])
        out = json.loads((self.d / "content/d02-pm.json").read_text())
        self.assertEqual((out["day"], out["slot"]), (2, "evening"))
        self.assertIn(w.DISCLAIMER, out["post_caption"])
        self.assertEqual(out["scenes"][0]["visual"]["type"], "clip")

    def test_garbage_and_failure_discarded(self):
        def boom(t): raise RuntimeError("down")
        self.assertEqual(w.generate([lambda t: "not json", boom], days=1, attempts=1), [])
        self.assertEqual(w.write([]), [])

    def test_fallback_to_next_provider(self):
        def boom(t): raise RuntimeError("quota")
        good = w.generate([boom, lambda t: json.dumps({"episodes": [episode(1), episode(2)]})], days=1)
        self.assertEqual(len(good), 2)

    def test_main_threshold(self):
        with mock.patch.object(w, "providers", side_effect=AssertionError("must not be called")):
            for i in range(2, 10):
                (self.d / "content" / f"d{i:02d}-am.json").write_text(json.dumps({"id": f"d{i:02d}-am", "day": i, "scenes": []}))
            self.assertEqual(w.main([]), 0)           # 9 unposted >= 8: no call
        (self.d / "state.json").write_text(json.dumps({"posted": {f"d{i:02d}-am": {} for i in range(2, 10)}}))
        with mock.patch.object(w, "providers", return_value=[]) as p:
            self.assertEqual(w.main([]), 0); p.assert_called_once()


if __name__ == "__main__":
    unittest.main()
