import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as dash_app
import dots
import insights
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
def test_focus(video, words):
    assert words in insights.focus(video)["why"]


def test_real_files_are_sound():
    posts = m.read("posts")
    keys = [(r["checked_on"], r["post_id"]) for r in posts]
    assert posts and len(keys) == len(set(keys))
    assert all(r["url"].startswith("https://") for r in posts)


@pytest.mark.parametrize("metric", list(dash_app.METRICS))
@pytest.mark.parametrize("platform", ["All", "YouTube", "Instagram"])
@pytest.mark.parametrize("axis", ["date", "age"])
def test_chart_matches_the_files(metric, platform, axis):
    drawn = sum(len(t.x) for t in dash_app.history(metric, platform, axis).data)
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
    assert page.count("<option") == len(dash_app.METRICS) + 3 + len(dash_app.AXES)
    assert build_site.render(dash_app.html.P("<script>")) == "<p>&lt;script&gt;</p>"


def post(pid="v01-yt-long", day="2026-01-02", **more):
    return {"checked_on": day, "post_id": pid, "post": pid, "platform": "YouTube", "format": "Long video", "published_on": "2026-01-01", "source": "Studio",
            "views": None, "impressions": None, "ctr_pct": None, "avg_pct_watched": None, "stayed_pct": None, "watch_hours": None, **more}


def test_chance_range_matches_a_known_wilson_interval():
    low, high = insights.chance_range(10, 100)
    assert (round(low, 2), round(high, 2)) == (5.52, 17.44)
    assert insights.chance_range(0, 50)[0] == 0


def test_focus_says_when_a_low_click_rate_could_be_luck():
    assert "all below 2%" in insights.focus(post(impressions=1500, ctr_pct=1.2))["sure"]
    assert "could still be luck" in insights.focus(post(impressions=1500, ctr_pct=1.8))["sure"]
    assert "about 30 clicks instead of 18" in insights.focus(post(impressions=1500, ctr_pct=1.2))["worth"]


def test_focus_moves_on_once_a_step_holds():
    ready = {"impressions": 5000, "ctr_pct": 5, "views": 300}
    assert insights.focus(post(**ready, avg_pct_watched=20))["title"] == "The opening"
    assert insights.focus(post(**ready, avg_pct_watched=28))["title"] == "Reach"


def test_next_read_dates():
    assert insights.next_read(post(day="2026-01-07")) == (7, "2026-01-08")
    assert insights.next_read(post(day="2026-01-08")) == (30, "2026-01-31")
    assert insights.next_read(post(day="2026-01-31")) is None


def test_breakout_needs_a_baseline():
    rows = [post(f"v0{i}-yt-long", views=v) for i, v in enumerate((100, 100, 100, 500), 1)]
    assert "breakout" in insights.findings(rows, [])[0]["title"]
    assert not insights.outliers(rows[1:]) and not insights.outliers(rows[:3] + [post("v04-yt-long", views=499)])


def test_age_axis_lines_posts_up_by_day():
    fig = dash_app.history("views", "YouTube", "age")
    assert min(x for t in fig.data for x in t.x) == 0 and fig.layout.xaxis.title.text == "Days since posting"


def test_momentum_direction_and_honesty():
    seen = lambda *v: [post(day=f"2026-01-0{i}", views=x) for i, x in enumerate(v, 2)]
    assert "slowing down: 5 a day, against 50" in insights.momentum(seen(0, 50, 55), "YouTube")["detail"]
    assert "speeding up" in insights.momentum(seen(0, 5, 55), "YouTube")["detail"]
    assert "stood still" in insights.momentum(seen(5, 5), "YouTube")["title"]
    assert "fell by 2" in insights.momentum(seen(5, 3), "YouTube")["detail"]
    lagging = seen(0, 50)
    lagging[0]["source"] = "Public count; can lag"
    assert insights.momentum(lagging, "YouTube")["sure"] == insights.HINT


def test_views_needed():
    assert insights.about(insights.views_needed(3000, 68)) == "159,000"
    assert insights.about(insights.views_needed(3000, 180)) == "60,000"
    assert insights.paces(68) == [68, 120, 180] and insights.paces(None) == []


def test_old_numbers_are_flagged():
    from datetime import date
    assert m.stale("2026-01-01", date(2026, 1, 3)) is None
    assert "3 days old" in m.stale("2026-01-01", date(2026, 1, 4))


def test_every_tab_has_its_panel():
    import re
    import build_site
    page = build_site.page()
    links, panels = re.findall(r'href="#([\w-]+)"', page), re.findall(r'id="tab-([\w-]+)"', page)
    assert links == panels and len(links) == len(set(links)) == 6 and page.count('class="panel on"') == 1
    assert "assets/tabs.js" in page


def test_read_time_is_the_latest_of_that_day():
    rows = [{"checked_on": d, "source": s} for d, s in (("2026-01-01", "read 23:00 GMT"), ("2026-01-02", "Studio, read 09:05 GMT; x"), ("2026-01-02", "read 12:17 GMT"), ("2026-01-02", None))]
    assert m.read_time(rows, "2026-01-02") == "12:17" and m.read_time(rows, "2026-01-03") is None


def test_sources_are_in_plain_words():
    assert m.plain("API; kept from 2026-12-23: impressions, ctr_pct, avg_watch_s") == "API; kept from 23\u00a0Dec: times shown, click rate, time watched"
