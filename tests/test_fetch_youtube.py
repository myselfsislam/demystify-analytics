import csv
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fetch_youtube as f
import metrics as m

LONG, SHORT = "yriXToRTmEk", "mIwUuk5fwiY"
BASE = """checked_on,post_id,post,platform,format,url,published_on,length_s,views,impressions,ctr_pct,avg_pct_watched,avg_watch_s,stayed_pct,watch_hours,likes,comments,shares,saves,source
2026-12-23,v01-yt-long,Old title,YouTube,Long video,https://youtu.be/yriXToRTmEk,2026-12-22,181,36,1500,1.2,37,67,,0.5,2,0,,,"Studio, read 14:41 GMT"
2026-12-23,v01-yt-short,Is it?,YouTube,Short,https://youtu.be/mIwUuk5fwiY,2026-12-22,54,38,,,43,,51.2,0.1,0,0,,,"Studio, read 14:41 GMT"
2026-12-23,v01-ig-reel,Is it?,Instagram,Reel,https://www.instagram.com/p/x/,2026-12-22,54,,,,,,,,2,0,0,0,"Insights, read 14:41 GMT; views shown as --"
"""


def video(i, title="T", status="public", when="2026-12-22T15:29:00Z", dur="PT3M2S", w=720, h=405, views=50):
    return {"id": i, "snippet": {"title": title, "publishedAt": when}, "status": {"privacyStatus": status}, "contentDetails": {"duration": dur},
            "player": {"embedWidth": str(w), "embedHeight": str(h)}, "statistics": {"viewCount": str(views), "likeCount": "3", "commentCount": "1"}}


class Fake:
    """Answers like Google does. No network."""
    def __init__(self, videos=None, analytics=True, reach=None, channel=f.CHANNEL):
        self.videos = videos or [video(LONG), video(SHORT, "Is it? #shorts", dur="PT55S", w=720, h=1280)]
        self.analytics, self.reach, self.channel, self.asked = analytics, reach, channel, []

    def call(self, url, params=None, body=None, raw=False):
        self.asked.append((url, params, body))
        if raw:
            return self.reach[url]
        if url.endswith("/channels"):
            return {"items": [{"id": self.channel, "statistics": {"subscriberCount": "5"}, "contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]}
        if url.endswith("/playlistItems"):
            return {"items": [{"contentDetails": {"videoId": v["id"]}} for v in self.videos]}
        if url.endswith("/videos"):
            return {"items": [v for v in self.videos if v["id"] in params["id"].split(",")]}
        if url.endswith("/jobs"):
            return {"jobs": [{"id": "j", "reportTypeId": f.REACH}]} if self.reach else {}
        if url.endswith("/reports") and "reporting" in url:
            return {"reports": [{"createTime": k, "downloadUrl": k} for k in self.reach]}
        names = ([params["dimensions"]] if "dimensions" in params else []) + params["metrics"].split(",")
        value = {"day": "2026-12-23", "views": 40, "estimatedMinutesWatched": 60, "averageViewDuration": 90, "averageViewPercentage": 49.44, "shares": 1}
        rows = [[value[n] for n in names]] if "insightTrafficSourceType" not in names else [["RELATED_VIDEO", 30], ["EXT_URL", 6], ["SOUND_PAGE", 2], ["HASHTAGS", 2]]
        return {"columnHeaders": [{"name": n} for n in names], **({"rows": rows} if self.analytics else {})}


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "posts.csv").write_text(BASE)
    (tmp_path / "channel.csv").write_text("checked_on,platform,followers,watch_hours_28d,views_28d,source\n2026-12-23,YouTube,2,0.6,67,Studio\n2026-12-23,Instagram,2,,,Profile\n")
    (tmp_path / "traffic.csv").write_text("checked_on,post_id,format,traffic_source,share_pct\n2026-12-23,v01-yt-long,Long video,Suggested videos,58\n")
    return tmp_path


def run(folder, google, day=24, save=True):
    """The whole path a real run takes, including add_check's own rules."""
    numbers, reach = f.collect(google, folder, datetime(2026, 12, day, 9, 5, tzinfo=timezone.utc))
    if save:
        (folder / "n.json").write_text(json.dumps(numbers))
        subprocess.run([sys.executable, str(ROOT / "add_check.py"), str(folder / "n.json"), "--dir", str(folder)], check=True, capture_output=True)
        f.write_reach(reach, folder)
    return {r["post_id"]: r for r in numbers["posts"]}, numbers


def test_current_and_late_numbers_are_joined(folder):
    posts, numbers = run(folder, Fake())
    a = posts["v01-yt-long"]
    assert (a["views"], a["likes"], a["comments"], a["avg_watch_s"], a["avg_pct_watched"], a["watch_hours"]) == (50, 3, 1, 90, 49.4, 1.0)
    assert (a["impressions"], a["ctr_pct"]) == (1500, 1.2) and "kept from 2026-12-23: impressions, ctr_pct" in a["source"]
    assert [(r["traffic_source"], r["share_pct"]) for r in numbers["traffic"] if r["post_id"] == "v01-yt-long"] == [("Suggested videos", 75), ("External", 15), ("Other", 10)]
    assert posts["v01-yt-short"]["post"] == "Is it?" and posts["v01-yt-short"]["stayed_pct"] == 51.2
    assert m.read_time(m.read("posts", folder), "2026-12-24") == "09:05"


def test_kept_numbers_run_out_and_never_look_new(folder):
    late = Fake(analytics=False)
    for day in (24, 25, 26, 27):
        posts, _ = run(folder, late, day)
        assert posts["v01-yt-long"]["ctr_pct"] == 1.2 and "kept from 2026-12-23" in posts["v01-yt-long"]["source"] and posts["v01-ig-reel"]["likes"] == 2
    posts, _ = run(folder, late, 28)
    assert "ctr_pct" not in posts["v01-yt-long"] and "stayed_pct" not in posts["v01-yt-short"] and "likes" not in posts["v01-ig-reel"]
    assert posts["v01-yt-long"]["views"] == 50


def test_running_twice_changes_nothing(folder):
    run(folder, Fake())
    first = (folder / "posts.csv").read_text()
    run(folder, Fake())
    assert (folder / "posts.csv").read_text() == first and first.count("2026-12-24") >= 3 and first.startswith(BASE)


def test_drafts_never_reach_the_public_page(folder):
    hidden = [video("SECRET00001", "Unreleased", s) for s in ("private",)] + [video("SECRET00002", "Unlisted", "unlisted")]
    reach = {"2026-12-25T00:00:00Z": f"date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n20261224,c,SECRET00001,9,0.1\n20261224,c,{LONG},2000,0.02\n"}
    run(folder, Fake(Fake().videos + hidden, reach=reach), 26)
    for name in ("posts", "traffic", "reach"):
        assert "SECRET" not in (folder / f"{name}.csv").read_text() and "Unreleased" not in (folder / f"{name}.csv").read_text()


def test_new_videos_get_the_next_number_of_their_type(folder):
    new = [video("AAAAAAAAAAA", "Two", when="2026-12-29T10:00:00Z"), video("BBBBBBBBBBB", "Two #Shorts", when="2027-01-01T10:00:00Z", dur="PT50S", w=720, h=1280),
           video("CCCCCCCCCCC", "Wide but brief", when="2027-01-02T10:00:00Z", dur="PT50S")]
    posts, _ = run(folder, Fake(Fake().videos + new), save=False)
    assert posts["v02-yt-long"]["post"] == "Two" and posts["v02-yt-short"]["post"] == "Two" and posts["v03-yt-long"]["post"] == "Wide but brief"


def test_a_missing_video_or_wrong_account_saves_nothing(folder):
    with pytest.raises(f.Problem, match="no longer public"):
        run(folder, Fake([video(LONG), video(SHORT, status="private")]))
    with pytest.raises(f.Problem, match="not the Demystify This"):
        run(folder, Fake(channel="UCother"))
    assert (folder / "posts.csv").read_text() == BASE


@pytest.mark.parametrize("rate,views", [(0.02, 60), (2, 60), (0.8, 30), (0.008, 30)])
def test_click_rate_is_read_right_whichever_way_google_writes_it(rate, views):
    rows = [{"day": "20261224", "video_id": LONG, "impressions": "2000", "ctr": str(rate)}]
    assert f.reach_total(rows, LONG, views)[0] == {"impressions": 2000, "ctr_pct": 2.0 if rate in (0.02, 2) else 0.8}


def test_reach_adds_days_replaces_corrections_and_never_falls_back(folder):
    head = "date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n"
    first = {"2026-12-24T00:00:00Z": head + f"20261222,c,{LONG},500,0.01\n"}
    posts, _ = run(folder, Fake(reach=first))
    assert posts["v01-yt-long"]["impressions"] == 1500  # Studio's newer, larger total stays
    more = {**first, "2026-12-25T00:00:00Z": head + f"20261223,c,{LONG},1500,0.02\n", "2026-12-26T00:00:00Z": head + f"20261222,c,{LONG},700,0.01\n"}
    posts, _ = run(folder, Fake(reach=more), 26)
    assert (posts["v01-yt-long"]["impressions"], posts["v01-yt-long"]["ctr_pct"]) == (2200, 1.7)
    google = Fake(reach=more)
    run(folder, google, 26)
    assert not [u for u, _, _ in google.asked if u.startswith("2026")]  # nothing downloaded again


def test_errors_are_clear_and_hide_the_login():
    class Reply:
        status_code, text = 403, ""
        def json(self):
            return {"error": {"status": "PERMISSION_DENIED", "message": "YouTube Analytics API has not been used in project 1 before or it is disabled."}}
    class Session:
        def get(self, *a, **k):
            return Reply()
    with pytest.raises(f.Problem, match="youtubeanalytics.googleapis.com answered 403: PERMISSION_DENIED YouTube Analytics API has not been used"):
        f.Google(Session()).call(f.ANALYTICS)


def test_not_connected_says_what_to_do(tmp_path, monkeypatch):
    pytest.importorskip("google.oauth2")
    monkeypatch.setattr(f, "TOKEN", tmp_path / "none.json")
    with pytest.raises(f.Problem, match="--login"):
        f.connect()


def test_the_login_file_is_private(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "CONFIG", tmp_path / "c")
    monkeypatch.setattr(f, "TOKEN", tmp_path / "c" / "analytics_token.json")
    f.save_token(type("C", (), {"to_json": lambda self: "{}"})())
    assert f.TOKEN.stat().st_mode & 0o777 == 0o600


def test_durations():
    assert [f.seconds(x) for x in ("PT3M2S", "PT55S", "PT1H", "P1DT1S", "P0D")] == [182, 55, 3600, 86401, 0]


def test_a_slower_view_count_never_makes_views_fall(folder):
    behind = Fake([video(LONG, views=34), video(SHORT, dur="PT55S", w=720, h=1280, views=37)])
    posts, _ = run(folder, behind)
    assert posts["v01-yt-long"]["views"] == 36 and "kept from 2026-12-23: views" in posts["v01-yt-long"]["source"]
    assert run(folder, Fake(), 25)[0]["v01-yt-long"]["views"] == 50
    assert "181.0" not in (folder / "posts.csv").read_text()


def test_views_youtube_really_removed_are_accepted_in_the_end(folder):
    behind = Fake([video(LONG, views=30), video(SHORT, dur="PT55S", w=720, h=1280, views=30)])
    assert [run(folder, behind, d)[0]["v01-yt-long"]["views"] for d in (24, 27, 28)] == [36, 36, 30]
