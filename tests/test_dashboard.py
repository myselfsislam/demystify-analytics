import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as dash_app
import dots
import metrics as m

VIDEO = {"impressions": 1500, "ctr_pct": 1.2}


def test_unknown_is_a_dash_and_zero_is_zero():
    assert (m.fmt(None), m.fmt(0.0), m.fmt(1500.0), m.fmt(52.5, "%"), m.fmt(100.0)) == ("–", "0", "1,500", "52.5%", "100")


def test_totals_use_only_the_latest_check_of_each_post():
    rows = [{"post_id": "a", "checked_on": "2026-01-02", "published_on": "x", "views": 5}, {"post_id": "a", "checked_on": "2026-01-01", "published_on": "x", "views": 3},
            {"post_id": "b", "checked_on": "2026-01-01", "published_on": "x", "views": None}]
    assert m.total(m.latest(rows), "views") == 5
    assert m.total([rows[2]], "views") is None


@pytest.mark.parametrize("video,words", [(None, "enough data"), ({**VIDEO, "impressions": None}, "enough data"), ({**VIDEO, "impressions": 999}, "too early"),
                                         (VIDEO, "title and thumbnail"), ({**VIDEO, "ctr_pct": 2}, "opening")])
def test_advice(video, words):
    assert words in m.advice(video)


def test_real_files_are_sound():
    posts = m.read("posts")
    keys = [(r["checked_on"], r["post_id"]) for r in posts]
    assert posts and len(keys) == len(set(keys))
    assert all(r["url"].startswith("https://") for r in posts)


@pytest.mark.parametrize("metric", list(dash_app.METRICS))
@pytest.mark.parametrize("platform", ["All", "YouTube", "Instagram"])
def test_chart_matches_the_files(metric, platform):
    drawn = sum(len(t.x) for t in dash_app.history(metric, platform).data)
    assert drawn == sum(r[metric] is not None and platform in ("All", r["platform"]) for r in m.read("posts"))


def test_page_and_layout_are_served():
    client = dash_app.server.test_client()
    assert client.get("/").status_code == 200
    body = client.get("/_dash-layout").get_data(as_text=True)
    assert "What to fix first" in body


def test_page_survives_empty_history(monkeypatch):
    first = m.read("posts")[:1]
    monkeypatch.setattr(m, "read", lambda name: first if name == "posts" else [])
    dash_app.layout()


@pytest.mark.parametrize("shown", [1, 1500, 2000, 2001, 48_000, 3_200_000])
def test_dot_field_is_honest(shown):
    step = dots.per_dot(shown)
    total, clicked = round(shown / step) or 1, round(shown * 0.012 / step)
    assert total <= 2000 and len(set(dots.places(clicked, total))) == clicked
    image = unquote(dots.field(shown, shown * 0.012))
    assert image.count("<circle") == clicked and image.count("h0") == total - clicked


def test_change_counts_only_posts_seen_twice():
    row = lambda d, p, v: {"checked_on": d, "post_id": p, "platform": "YouTube", "views": v}
    assert m.change([row("2026-01-01", "a", 5), row("2026-01-02", "a", 9), row("2026-01-02", "b", 50)], "YouTube", "views") == (4, "2026-01-01")
    assert m.change([row("2026-01-01", "a", 5)], "YouTube", "views") == (None, None)


def test_static_page_matches_the_app():
    import build_site
    page = build_site.page()
    for r in m.latest(m.read("posts")):
        assert r["url"] in page and m.fmt(r["views"]) in page
    assert page.count("<option") == len(dash_app.METRICS) + 3
    assert build_site.render(dash_app.html.P("<script>")) == "<p>&lt;script&gt;</p>"
