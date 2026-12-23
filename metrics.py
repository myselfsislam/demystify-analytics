"""Reads the CSV files and works out what the dashboard shows. No Dash code here."""
import csv
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
NUMBERS = {"length_s", "views", "impressions", "ctr_pct", "avg_pct_watched", "avg_watch_s", "stayed_pct", "watch_hours",
           "likes", "comments", "shares", "saves", "followers", "watch_hours_28d", "views_28d", "share_pct"}


def read(name, folder=HERE):
    with open(Path(folder) / f"{name}.csv", newline="") as f:
        return [{k: (float(v) if v else None) if k in NUMBERS else v for k, v in row.items()} for row in csv.DictReader(f)]


WORDS = {"ctr_pct": "click rate", "avg_pct_watched": "percentage watched", "avg_watch_s": "time watched", "stayed_pct": "stayed to watch", "watch_hours": "watch hours",
         "impressions": "times shown"}


def plain(source):
    """A source note without column names or computer dates."""
    source = re.sub("|".join(WORDS), lambda x: WORDS[x.group()], source)
    return re.sub(r"\d{4}-\d\d-\d\d", lambda x: day(x.group()), source)


def fmt(value, unit=""):
    """An unknown number is a dash, never zero."""
    return "–" if value is None else f"{value:,.1f}".removesuffix(".0") + unit


def day(iso, year=False):
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}" if year else f"{d.day}\u00a0{d:%b}"


def label(row):
    return f"V{int(row['post_id'][1:3])} {'long' if row['format'] == 'Long video' else row['format']}"


def latest(posts):
    last = {}
    for r in posts:
        if r["post_id"] not in last or r["checked_on"] > last[r["post_id"]]["checked_on"]:
            last[r["post_id"]] = r
    return sorted(last.values(), key=lambda r: r["published_on"], reverse=True)


def total(rows, key):
    known = [r[key] for r in rows if r[key] is not None]
    return round(sum(known), 1) if known else None


def channel_now(channel, platform):
    rows = [r for r in channel if r["platform"] == platform]
    return max(rows, key=lambda r: r["checked_on"]) if rows else {}


def newest_traffic(traffic, fmt_name):
    rows = [r for r in traffic if r["format"] == fmt_name]
    if not rows:
        return []
    key = max((r["checked_on"], r["post_id"]) for r in rows)
    return [r for r in rows if (r["checked_on"], r["post_id"]) == key]


def clicks(video):
    """Estimated clicks on the video when YouTube showed it. Studio rounds both numbers, so this is approximate."""
    if not video or video["impressions"] is None or video["ctr_pct"] is None:
        return None
    return round(video["impressions"] * video["ctr_pct"] / 100)


def change(posts, platform, key):
    """How much the total moved since the check before, counting only posts with a number at both checks."""
    days = sorted({r["checked_on"] for r in posts})
    if len(days) < 2:
        return None, None
    at = lambda d: {r["post_id"]: r[key] for r in posts if r["checked_on"] == d and r["platform"] == platform and r[key] is not None}
    before, now = at(days[-2]), at(days[-1])
    both = before.keys() & now.keys()
    return (sum(now[p] - before[p] for p in both), days[-2]) if both else (None, None)


def clock(seconds):
    return "–" if seconds is None else f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def stale(checked, today):
    """A warning when nobody has checked for more than two days, or None."""
    days = (today - date.fromisoformat(checked)).days
    return f"These numbers are {days} days old." if days > 2 else None


def read_time(posts, checked):
    """The latest time written in that day's sources, such as "read 14:41 GMT", or None."""
    times = [t for r in posts if r["checked_on"] == checked for t in re.findall(r"read (\d\d:\d\d) GMT", r.get("source") or "")]
    return max(times, default=None)
