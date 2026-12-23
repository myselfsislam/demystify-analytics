"""Reads the CSV files and works out what the dashboard shows. No Dash code here."""
import csv
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
NUMBERS = {"length_s", "views", "impressions", "ctr_pct", "avg_pct_watched", "avg_watch_s", "stayed_pct", "watch_hours",
           "likes", "comments", "shares", "saves", "followers", "watch_hours_28d", "views_28d", "share_pct"}


def read(name, folder=HERE):
    with open(Path(folder) / f"{name}.csv", newline="") as f:
        return [{k: (float(v) if v else None) if k in NUMBERS else v for k, v in row.items()} for row in csv.DictReader(f)]


def fmt(value, unit=""):
    """An unknown number is a dash, never zero."""
    return "–" if value is None else f"{value:,.1f}".removesuffix(".0") + unit


def day(iso, year=False):
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}" if year else f"{d.day} {d:%b}"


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


def advice(video):
    """What to fix first on the newest long video. YouTube: half of channels and videos have a 2% to 10% click rate."""
    if not video or video["impressions"] is None or video["ctr_pct"] is None:
        return "YouTube hasn't shown enough data yet."
    if video["impressions"] < 1000:
        return "It has been shown fewer than 1,000 times, so it's too early to judge."
    if video["ctr_pct"] < 2:
        return ("Few people are clicking, so work on the title and thumbnail first. YouTube says about half of all channels and "
                "videos get between 2% and 10%, and new videos vary more, so check again after 7 days.")
    return "Clicks are at or above 2%, so look at the opening and how long people stay."
