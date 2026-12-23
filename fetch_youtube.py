"""Reads the channel's YouTube numbers through Google's official APIs, without Chrome, and saves them as today's check.

  python3 fetch_youtube.py --login     once, by the owner: opens a browser to allow read-only access
  python3 fetch_youtube.py --dry-run   shows what would be saved
  python3 fetch_youtube.py             saves it to the CSV files

The access is read-only and separate from the upload login. It is kept in ~/.config/demystify/, never in this folder.
Where each number comes from:
  Data API       views, likes, comments, subscribers: close to current. Views can run a little behind Studio.
  Analytics API  time watched, percentage watched, shares, traffic sources: 2 to 3 days behind.
  Reporting API  times shown and click rate: one report a day, first one within about 48 hours of --login.
  Not available  "stayed to watch" for Shorts. Only Studio shows it.
A number the APIs don't have yet is kept from the last check for up to KEEP_DAYS, and its source says so. After that it is a dash."""
import csv
import io
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import metrics as m

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("DEMYSTIFY_CONFIG", Path.home() / ".config" / "demystify"))
TOKEN = CONFIG / "analytics_token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.readonly", "https://www.googleapis.com/auth/yt-analytics.readonly"]
CHANNEL = "UCO21KvVS_6E_Fcyfggrgn9Q"
DATA, ANALYTICS, REPORTING = "https://www.googleapis.com/youtube/v3/", "https://youtubeanalytics.googleapis.com/v2/reports", "https://youtubereporting.googleapis.com/v1/"
REACH = "channel_reach_basic_a1"
KEEP_DAYS = 4
KEEP = ("views", "impressions", "ctr_pct", "avg_pct_watched", "avg_watch_s", "stayed_pct", "watch_hours", "shares")
SOURCES = {"RELATED_VIDEO": "Suggested videos", "SUBSCRIBER": "Browse features", "SHORTS": "Shorts feed", "YT_SEARCH": "YouTube search", "EXT_URL": "External",
           "YT_CHANNEL": "Channel pages", "YT_OTHER_PAGE": "Other YouTube features", "NO_LINK_OTHER": "Direct or unknown", "PLAYLIST": "Playlists",
           "NOTIFICATION": "Notifications", "END_SCREEN": "End screens"}


class Problem(Exception):
    """Something the owner can act on. Nothing is saved."""


class Google:
    """Read-only calls. Error messages never include the login."""
    def __init__(self, session):
        self.session = session

    def call(self, url, params=None, body=None, raw=False):
        r = self.session.post(url, json=body, timeout=30) if body else self.session.get(url, params=params, timeout=30)
        if r.status_code != 200:
            try:
                error = r.json()["error"]
                reason = f"{error.get('status', '')} {error.get('message', '')}"
            except (ValueError, KeyError, TypeError):
                reason = "no reason given"
            raise Problem(f"{url.split('?')[0].split('/')[2]} answered {r.status_code}: {reason[:300]}")
        return r.text if raw else r.json()


def save_token(creds):
    CONFIG.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = TOKEN.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(creds.to_json())
    tmp.replace(TOKEN)


def connect(login=False):
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import AuthorizedSession, Request
    from google.oauth2.credentials import Credentials
    if login:
        from google_auth_oauthlib.flow import InstalledAppFlow
        print("A browser window opens. Choose the CHANNEL's Google account and allow both read-only permissions.")
        creds = InstalledAppFlow.from_client_secrets_file(str(CONFIG / "client_secret.json"), SCOPES).run_local_server(port=0)
        missing = set(SCOPES) - set(getattr(creds, "granted_scopes", None) or SCOPES)
        if missing:
            raise Problem("Not every permission was ticked. Run --login again and tick both boxes.")
        google = Google(AuthorizedSession(creds))
        check_channel(google)  # before saving, so the wrong account is never kept
        save_token(creds)
        return google
    if not TOKEN.is_file():
        raise Problem("Not connected yet. The owner runs: python3 fetch_youtube.py --login")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError:
            raise Problem("The YouTube permission has expired. The owner runs: python3 fetch_youtube.py --login") from None
        except TransportError:
            raise Problem("No internet connection to Google.") from None
        save_token(creds)
    return Google(AuthorizedSession(creds))


def check_channel(google):
    items = google.call(DATA + "channels", {"part": "statistics,contentDetails", "mine": "true"}).get("items", [])
    if not items or items[0]["id"] != CHANNEL:
        raise Problem("That Google account is not the Demystify This channel. Run --login again and choose the channel's account.")
    return items[0]


def reach_job(google, create=False):
    """The daily report with times shown and click rate. YouTube only makes it after someone asks once."""
    jobs = google.call(REPORTING + "jobs").get("jobs", [])
    job = next((j for j in jobs if j["reportTypeId"] == REACH), None)
    if not job and create:
        job = google.call(REPORTING + "jobs", body={"reportTypeId": REACH, "name": "Demystify dashboard reach"})
    return job


def public_videos(google, playlist):
    """Only public videos: this page is public, so drafts and scheduled videos must never appear."""
    ids, page = [], None
    while True:
        got = google.call(DATA + "playlistItems", {"part": "contentDetails", "playlistId": playlist, "maxResults": 50, **({"pageToken": page} if page else {})})
        ids += [i["contentDetails"]["videoId"] for i in got.get("items", [])]
        page = got.get("nextPageToken")
        if not page:
            break
    videos = []
    for n in range(0, len(ids), 50):
        videos += google.call(DATA + "videos", {"part": "snippet,contentDetails,statistics,status,player", "id": ",".join(ids[n:n + 50]), "maxWidth": 720}).get("items", [])
    return sorted((v for v in videos if v["status"]["privacyStatus"] == "public"), key=lambda v: v["snippet"]["publishedAt"])


def seconds(iso):
    d, h, mi, s = (int(x or 0) for x in re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso).groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def kind(video):
    """YouTube doesn't label Shorts here, so: upright or square, and three minutes at most."""
    p = video.get("player", {})
    upright = int(p.get("embedHeight", 0)) >= int(p.get("embedWidth", 1))
    return "Short" if upright and seconds(video["contentDetails"]["duration"]) <= 180 else "Long video"


def identify(videos, history):
    """Known videos keep their id. A new one gets the next number of its own type."""
    known = {r["url"].rsplit("/", 1)[1]: r for r in history if r["platform"] == "YouTube"}
    top = {k: max([int(r["post_id"][1:3]) for r in known.values() if r["format"] == k], default=0) for k in ("Long video", "Short")}
    out = []
    for v in videos:
        old = known.get(v["id"])
        if old:
            row = {k: old[k] for k in ("post_id", "platform", "format", "url", "published_on")}
        else:
            f = kind(v)
            top[f] += 1
            row = {"post_id": f"v{top[f]:02d}-yt-{'long' if f == 'Long video' else 'short'}", "platform": "YouTube", "format": f, "url": f"https://youtu.be/{v['id']}",
                   "published_on": v["snippet"]["publishedAt"][:10]}
        row["post"] = re.sub(r"\s*#shorts\b", "", v["snippet"]["title"], flags=re.I).strip()
        row["length_s"] = tidy(old["length_s"]) if old else seconds(v["contentDetails"]["duration"])
        out.append((v, row))
    return out


def report(google, start, end, metrics, **more):
    got = google.call(ANALYTICS, {"ids": "channel==MINE", "startDate": start, "endDate": end, "metrics": metrics, **more})
    names = [c["name"] for c in got.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in got.get("rows", [])]


def watch_numbers(google, video_id, start, today):
    """Totals since publishing and the last day they cover, or nothing while YouTube is still counting."""
    begin = (date.fromisoformat(start) - timedelta(1)).isoformat()  # YouTube counts days in Pacific time
    only = {"filters": f"video=={video_id}"}
    days = [r["day"] for r in report(google, begin, today, "views,averageViewPercentage", dimensions="day", **only) if r["views"]]
    rows = report(google, begin, today, "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,shares", **only) if days else []
    if not rows or not rows[0]["views"]:
        return {}, None, []
    r = rows[0]
    traffic = report(google, begin, today, "views", dimensions="insightTrafficSourceType", **only)
    return ({"watch_hours": round(r["estimatedMinutesWatched"] / 60, 1), "avg_watch_s": round(r["averageViewDuration"]), "avg_pct_watched": round(r["averageViewPercentage"], 1),
             "shares": r["shares"]}, max(days), shares_of(traffic))


def shares_of(rows):
    total, by = sum(r["views"] for r in rows), {}
    for r in rows:
        name = SOURCES.get(r["insightTrafficSourceType"], "Other")
        by[name] = by.get(name, 0) + r["views"]
    return [(n, round(100 * v / total)) for n, v in sorted(by.items(), key=lambda x: (x[0] == "Other", -x[1])) if v] if total else []


def update_reach(google, public, folder):
    """Adds new daily reports to reach.csv, because YouTube deletes them after 30 to 60 days. A newer report for a day replaces the older one."""
    path = folder / "reach.csv"
    saved = {}
    if path.is_file():
        with open(path, newline="") as f:
            saved = {(r["day"], r["video_id"]): r for r in csv.DictReader(f)}
    job = reach_job(google)
    reports, page = [], None
    while job:
        got = google.call(REPORTING + f"jobs/{job['id']}/reports", {"pageSize": 100, **({"pageToken": page} if page else {})})
        reports += got.get("reports", [])
        page = got.get("nextPageToken")
        if not page:
            break
    have = max((r["report"] for r in saved.values()), default="")
    for rep in sorted((r for r in reports if r["createTime"] > have), key=lambda r: r["createTime"]):
        rows = list(csv.DictReader(io.StringIO(google.call(rep["downloadUrl"], raw=True))))
        days = {r["date"] for r in rows}
        saved = {k: v for k, v in saved.items() if k[0] not in days}
        for r in rows:
            if r["video_id"] in public:
                saved[r["date"], r["video_id"]] = {"day": r["date"], "video_id": r["video_id"], "impressions": r["video_thumbnail_impressions"],
                                                  "ctr": r["video_thumbnail_impressions_ctr"], "report": rep["createTime"]}
    return [saved[k] for k in sorted(saved)]


def write_reach(rows, folder):
    if rows:
        tmp = folder / "reach.csv.tmp"
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, ("day", "video_id", "impressions", "ctr", "report"), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        tmp.replace(folder / "reach.csv")


def reach_total(rows, video_id, views):
    """Times shown and click rate since publishing. Google doesn't say if the rate is 1.2 or 0.012 for 1.2%, so check it against the views."""
    mine = [(float(r["impressions"]), float(r["ctr"] or 0)) for r in rows if r["video_id"] == video_id]
    shown = sum(i for i, _ in mine)
    if not shown:
        return {}, None
    clicks = sum(i * c for i, c in mine)
    if max(c for _, c in mine) > 1 or clicks > 1.5 * max(views, 1):
        clicks /= 100
    return {"impressions": int(shown), "ctr_pct": round(100 * clicks / shown, 1)}, max(r["day"] for r in rows if r["video_id"] == video_id)


def tidy(value):
    return int(value) if isinstance(value, float) and value.is_integer() else value


def kept_from(row, field):
    """The day a number was really read, even if it was carried over since."""
    for day, fields in re.findall(r"kept from (\d{4}-\d\d-\d\d): ([\w ,]+)", row["source"]):
        if field in fields.split(", "):
            return day
    return row["checked_on"]


def carry(row, last, today):
    """Fills numbers the APIs don't have yet from the last check, and says so in the source."""
    if not last:
        return
    for a, b in (("views", None), ("impressions", "ctr_pct"), ("watch_hours", None)):  # running totals can't fall: a slower count (the API runs behind Studio) never replaces a newer reading
        if None not in (row.get(a), last.get(a)) and row[a] < last[a] and age_of(last, a, today) <= KEEP_DAYS:
            row.pop(a)
            row.pop(b, None)
    by_day = {}
    for f in KEEP:
        if row.get(f) is None and last.get(f) is not None and age_of(last, f, today) <= KEEP_DAYS:
            row[f] = tidy(last[f])
            by_day.setdefault(kept_from(last, f), []).append(f)
    for d, fields in sorted(by_day.items()):
        row["source"] += f"; kept from {d}: {', '.join(fields)}"


def age_of(row, field, today):
    return (date.fromisoformat(today) - date.fromisoformat(kept_from(row, field))).days


def other_posts(history, today):
    """Posts this script can't read (Instagram): repeat the last check for a few days, then leave the numbers out."""
    out = []
    for last in m.latest(history):
        if last["platform"] == "YouTube":
            continue
        if last["checked_on"] == today:
            out.append({k: tidy(v) for k, v in last.items() if v not in (None, "")})
            continue
        fields = [k for k in ("likes", "comments", "saves", *KEEP) if last.get(k) is not None and age_of(last, k, today) <= KEEP_DAYS]
        days = sorted({kept_from(last, k) for k in fields})
        source = re.sub(r"read (\d\d:\d\d GMT)", r"at \1", last["source"].split("; kept from")[0])
        source += "".join(f"; kept from {d}: {', '.join(k for k in fields if kept_from(last, k) == d)}" for d in days) or "; not read"
        out.append({**{k: last[k] for k in ("post_id", "post", "platform", "format", "url", "published_on")}, "length_s": tidy(last["length_s"]), "checked_on": today,
                    **{k: tidy(last[k]) for k in fields}, "source": source})
    return out


def collect(google, folder, now):
    today, at = now.strftime("%Y-%m-%d"), now.strftime("%H:%M GMT")
    history, old_traffic = m.read("posts", folder), m.read("traffic", folder)
    last = {r["post_id"]: r for r in m.latest(history)}
    channel = check_channel(google)
    videos = identify(public_videos(google, channel["contentDetails"]["relatedPlaylists"]["uploads"]), history)
    gone = {p for p, r in last.items() if r["platform"] == "YouTube"} - {row["post_id"] for _, row in videos}
    if gone:
        raise Problem(f"These videos are no longer public: {', '.join(sorted(gone))}. Nothing saved: ask the owner.")
    reach = update_reach(google, {v["id"] for v, _ in videos}, folder)
    posts, traffic = [], []
    for v, row in videos:
        count = {k: int(v["statistics"][k]) for k in ("viewCount", "likeCount", "commentCount") if k in v["statistics"]}
        row.update(checked_on=today, source=f"YouTube API, read {at}", **{n: count[k] for n, k in (("views", "viewCount"), ("likes", "likeCount"), ("comments", "commentCount")) if k in count})
        watched, until, ways = watch_numbers(google, v["id"], row["published_on"], today)
        shown, shown_until = reach_total(reach, v["id"], row.get("views", 0)) if row["format"] == "Long video" else ({}, None)
        row.update(watched, **shown)
        row["source"] += (f"; watch numbers to {until}" if until else "") + (f"; impressions to {shown_until}" if shown_until else "")
        carry(row, last.get(row["post_id"]), today)
        posts.append(row)
        if ways:
            traffic += [{"checked_on": today, "post_id": row["post_id"], "format": row["format"], "traffic_source": n, "share_pct": s} for n, s in ways]
        else:
            traffic += [{k: tidy(x) for k, x in r.items()} for r in old_traffic if r["checked_on"] == today and r["post_id"] == row["post_id"]]
    total = {"checked_on": today, "platform": "YouTube", "source": f"YouTube API, read {at}"}
    if not channel["statistics"].get("hiddenSubscriberCount"):
        total["followers"] = int(channel["statistics"]["subscriberCount"])
    month = report(google, (now - timedelta(28)).strftime("%Y-%m-%d"), today, "views,estimatedMinutesWatched")
    if month and month[0]["views"]:
        total.update(views_28d=month[0]["views"], watch_hours_28d=round(month[0]["estimatedMinutesWatched"] / 60, 1))
    channels = [total]
    for name in ("YouTube", "Instagram"):
        before = m.channel_now(m.read("channel", folder), name)
        if not before or (date.fromisoformat(today) - date.fromisoformat(kept_from(before, "all"))).days > KEEP_DAYS:
            continue
        note = before["source"] if before["checked_on"] == today else f"{before['source'].split('; kept from')[0]}; kept from {kept_from(before, 'all')}: all"
        if name == "Instagram":
            channels.append({**{k: tidy(v) for k, v in before.items() if v not in (None, "")}, "checked_on": today, "source": note})
        elif "watch_hours_28d" not in total and before["watch_hours_28d"] is not None:
            total.update({k: tidy(before[k]) for k in ("views_28d", "watch_hours_28d") if before[k] is not None})
            total["source"] += f"; 28-day numbers kept from {kept_from(before, 'all')}: all"
    return {"posts": posts + other_posts(history, today), "channel": channels, "traffic": traffic}, reach


def main(args):
    if args == ["--login"]:
        google = connect(login=True)
        reach_job(google, create=True)
        print("Connected, read-only. Times shown and click rate start within about 48 hours.")
        return
    if args not in ([], ["--dry-run"]):
        raise Problem("Use --login, --dry-run or nothing.")
    numbers, reach = collect(connect(), HERE, datetime.now(timezone.utc))
    if args:
        print(json.dumps(numbers, indent=1, ensure_ascii=False))
        return
    (HERE / "build").mkdir(exist_ok=True)
    (HERE / "build" / "numbers.json").write_text(json.dumps(numbers, indent=1, ensure_ascii=False))
    subprocess.run([sys.executable, str(HERE / "add_check.py"), str(HERE / "build" / "numbers.json")], check=True)
    write_reach(reach, HERE)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Problem as p:
        sys.exit(f"STOPPED, nothing saved: {p}")
