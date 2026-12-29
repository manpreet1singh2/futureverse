import pytest


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("FUTUREVERSE_HOME", str(tmp_path))
    for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "settings.local.json").write_text('{"cloud_posts_per_24h": 24}')      # the pacing tests describe an hourly account, whatever the live pace is
    return tmp_path


@pytest.fixture(autouse=True)
def only_the_hand_written_episodes(monkeypatch):
    """The cloud writer keeps adding episodes to content/episodes_auto.json. The tests describe the 50 hand-written ones, so they must not depend on that file."""
    import json
    from futureverse import cloud, stories
    from futureverse.config import ROOT
    base = lambda: json.loads((ROOT / "content/episodes.json").read_text())
    monkeypatch.setattr(cloud, "all_episodes", base)
    monkeypatch.setattr(stories, "all_episodes", base)


@pytest.fixture(autouse=True)
def no_live_trends(monkeypatch):
    """Tests never reach the network for trending topics or news."""
    from futureverse import news, trends
    monkeypatch.setattr(news, "headlines", lambda used=(), now=None: [])
    monkeypatch.setattr(trends, "pick", lambda: None)
