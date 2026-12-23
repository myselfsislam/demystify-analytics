"""Turns the numbers into findings: the weakest step, how sure we are, and what to do. Everything is worked out from the CSV files,
so it updates with each check. The lines below are the channel's own working lines, not YouTube rules (except where it says so)."""
import math
from datetime import date, timedelta
from statistics import median

import metrics as m

CLICK_LINE = 2        # %, YouTube: about half of channels and videos sit between 2% and 10%
WATCH_LINE = 28       # % of a long video
STAY_LINE = 50        # % of Shorts viewers who stay instead of swiping
ENOUGH_SHOWN = 1000   # showings before a click rate is worth judging
ENOUGH_VIEWS = 100    # views before a watch number is more than a hint
BASELINE = 3          # earlier posts of the same type before "usual" means anything
OUTLIER = 5           # times the usual views
PROBLEMS = ("The click", "The opening", "Getting it shown")
READS = (7, 30)       # days after publishing when a post is judged
RECOMMENDED = ("Suggested videos", "Browse features")
CLEAR, HINT = "Clear", "Early hint"


def chance_range(pct, shown):
    """Where the true click rate probably is (95% Wilson interval), because a small sample moves by luck alone."""
    p, z = pct / 100, 1.96
    middle, spread = p + z * z / (2 * shown), z * math.sqrt(p * (1 - p) / shown + z * z / (4 * shown * shown))
    scale = 1 + z * z / shown
    return max(0, 100 * (middle - spread) / scale), 100 * (middle + spread) / scale


def one(value):
    """One decimal, for estimates."""
    return m.fmt(round(value, 1))


def about(value):
    """Three meaningful figures, so an estimate doesn't look exact."""
    digits = max(0, len(str(int(value))) - 3)
    return f"{round(value, -digits):,.0f}"


def age(row):
    return (date.fromisoformat(row["checked_on"]) - date.fromisoformat(row["published_on"])).days


def next_read(row):
    """The next day this post should be judged, or None when both reads are behind it."""
    for days in READS:
        if age(row) < days:
            return days, (date.fromisoformat(row["published_on"]) + timedelta(days)).isoformat()
    return None


def focus(video):
    """The one thing to fix first on the newest long video: heading, why, what it is worth, how sure."""
    out = lambda title, why, worth=None, sure=None: {"title": title, "why": why, "worth": worth, "sure": sure}
    if not video or video["impressions"] is None or video["ctr_pct"] is None:
        return out("Nothing yet", "YouTube hasn't shown enough data yet.")
    shown, rate, watched = video["impressions"], video["ctr_pct"], video.get("avg_pct_watched")
    if shown < ENOUGH_SHOWN:
        return out("Getting it shown", f"It has been shown fewer than {ENOUGH_SHOWN:,} times, so it's too early to judge the title or the video. Bring in viewers from outside YouTube.")
    if rate < CLICK_LINE:
        low, high = chance_range(rate, shown)
        return out("The click", "Few people are clicking, so work on the title and thumbnail before anything else.",
                   f"At {CLICK_LINE}%, the same {m.fmt(shown)} showings would bring about {shown * CLICK_LINE / 100:,.0f} clicks instead of {m.clicks(video):,}.",
                   f"Allowing for luck, the real rate is probably {one(low)}% to {one(high)}%. "
                   + (f"That is all below {CLICK_LINE}%." if high < CLICK_LINE else f"That reaches {CLICK_LINE}%, so this could still be luck."))
    if watched is None:
        return out("The opening", f"Clicks are at or above {CLICK_LINE}%, so look at the opening and how long people stay.")
    if watched < WATCH_LINE:
        return out("The opening", f"People click but leave early: they watch {m.fmt(watched, '%')}, under our {WATCH_LINE}% line. Rebuild the opening and cut the slowest part.",
                   sure=hint_note(video))
    return out("Reach", "People click and stay, so the opening and the title are doing their job. Make the next video on a closely related idea and bring in more viewers.",
               sure=hint_note(video))


def hint_note(row):
    if row.get("views") is None or row["views"] < ENOUGH_VIEWS:
        return f"This rests on {m.fmt(row.get('views'))} views. Treat it as a hint until about {ENOUGH_VIEWS}."
    return None


def kind(row):
    return row["format"].replace("Long", "long")


def certainty(row):
    return HINT if hint_note(row) else CLEAR


def finding(state, title, detail, sure):
    """state: good, fix or watch."""
    return {"kind": state, "title": title, "detail": detail, "sure": sure}


def outliers(now):
    found = []
    for r in now:
        if r["views"] is None:
            continue
        others = [o["views"] for o in now if o["format"] == r["format"] and o["post_id"] != r["post_id"] and o["views"] is not None]
        if len(others) >= BASELINE and median(others) > 0 and r["views"] >= OUTLIER * median(others):
            found.append(finding("good", f"“{r['post']}” is a breakout {kind(r)}", f"{m.fmt(r['views'])} views, {one(r['views'] / median(others))} times the usual {kind(r)}. "
                                 "Make the next two on that idea, from new angles.", CLEAR))
    return found


def momentum(posts, platform):
    """What moved since the last check, and whether views are speeding up or slowing down."""
    by, since = m.change(posts, platform, "views")
    if by is None:
        return None
    days = sorted({r["checked_on"] for r in posts})
    at = lambda d: {r["post_id"]: r for r in posts if r["checked_on"] == d and r["platform"] == platform and r["views"] is not None}
    before, now = at(since), at(days[-1])
    gap = lambda a, b: (date.fromisoformat(b) - date.fromisoformat(a)).days
    if by <= 0:
        return finding("watch", f"{platform} views stood still", f"No new views since {m.day(since)}." if by == 0 else
                       f"The count fell by {m.fmt(-by)} since {m.day(since)}. Platforms sometimes remove views after a check.", CLEAR)
    top = max(before.keys() & now.keys(), key=lambda p: now[p]["views"] - before[p]["views"])
    gained = now[top]["views"] - before[top]["views"]
    detail = f"The {kind(now[top])} “{now[top]['post']}” brought {m.fmt(gained)} of them." if gained >= by / 4 else "The gain is spread over several posts."
    if now.keys() - before.keys():
        detail += " Posts with no count at the last check aren't included."
    sure = CLEAR
    if any("can lag" in before[p].get("source", "") for p in before.keys() & now.keys()):
        detail += f" The {m.day(since)} count was public and can lag, so the real rise may be smaller."
        sure = HINT
    if len(days) > 2:
        earlier = at(days[-3])
        same = earlier.keys() & before.keys() & now.keys()
        if same:
            first = sum(before[p]["views"] - earlier[p]["views"] for p in same) / gap(days[-3], since)
            last = sum(now[p]["views"] - before[p]["views"] for p in same) / gap(since, days[-1])
            if first > 0 and not 0.75 < last / first < 1.33:
                detail += f" Views are {'speeding up' if last > first else 'slowing down'}: {one(last)} a day, against {one(first)} before."
    return finding("good", f"{platform} gained {m.fmt(by)} views since {m.day(since)}", detail, sure)


def watch_time(now):
    """Which format earns the watch time that counts towards income."""
    rows = [r for r in now if r["platform"] == "YouTube" and r["watch_hours"] is not None and r["views"]]
    longs = [r for r in rows if r["format"] == "Long video"]
    if not longs or len(longs) == len(rows):
        return None
    hours, views = m.total(rows, "watch_hours"), m.total(rows, "views")
    if not hours:
        return None
    share, seen = 100 * m.total(longs, "watch_hours") / hours, 100 * m.total(longs, "views") / views
    if share <= seen:
        return None
    return finding("good", "Long videos earn the watch time", f"They have about {share:.0f}% of the watch hours from {seen:.0f}% of the views. "
                   "Views in the Shorts feed don't count towards YouTube's watch-hour gates, so Shorts should lead people to the long videos.", HINT if views < ENOUGH_VIEWS else CLEAR)


def short_opening(now):
    short = next((r for r in now if r["format"] == "Short" and r["stayed_pct"] is not None), None)
    if not short:
        return None
    left, weak = 100 - short["stayed_pct"], short["stayed_pct"] < STAY_LINE
    return finding("fix" if weak else "watch", f"{m.fmt(left)}% swipe past the newest Short",
                   f"{m.fmt(short['stayed_pct'], '%')} stay, {'under' if weak else 'at or above'} our {STAY_LINE}% line. The first second decides this, so start on the surprise.", certainty(short))


def sources(traffic, now):
    rows = m.newest_traffic(traffic, "Long video")
    if not rows:
        return None
    pushed = sum(r["share_pct"] for r in rows if r["traffic_source"] in RECOMMENDED)
    outside = next((r["share_pct"] for r in rows if r["traffic_source"].startswith("External")), None)
    tail = (f"Links from other sites and apps bring {m.fmt(outside, '%')}." if outside is not None else
            "Links from other sites and apps aren't listed as a source of their own yet.")
    video = next((r for r in now if r["post_id"] == rows[0]["post_id"]), {})
    if pushed >= 50:
        return finding("watch", f"YouTube itself brings {m.fmt(pushed, '%')} of the long video's views", f"That is good for reach, but it depends on one source. {tail}", certainty(video))
    top = max(rows, key=lambda r: r["share_pct"])
    return finding("watch", f"{top['traffic_source']} is the long video's main source", f"It brings {m.fmt(top['share_pct'], '%')} of views." + ("" if top["traffic_source"].startswith("External") else f" {tail}"), certainty(video))


def findings(posts, traffic):
    """Breakouts and problems first, then what to watch, then what is going well."""
    now = m.latest(posts)
    found = outliers(now) + [f for f in (short_opening(now), sources(traffic, now), momentum(posts, "YouTube"), momentum(posts, "Instagram"), watch_time(now)) if f]
    return sorted(found, key=lambda f: 0 if "breakout" in f["title"] else {"fix": 1, "watch": 2, "good": 3}[f["kind"]])


def gaps(posts):
    """What the numbers can't tell us yet, and when they will."""
    now, out = m.latest(posts), []
    longs = [r for r in now if r["format"] == "Long video" and r["views"] is not None]
    if len(longs) <= BASELINE:
        need = BASELINE + 1 - len(longs)
        out.append(f"What a normal video looks like here. That needs {need} more long video{'s' if need > 1 else ''}.")
    for platform in sorted({r["platform"] for r in now}):
        rows = [r for r in now if r["platform"] == platform]
        if all(r["views"] is None for r in rows):
            out.append(f"{platform} reach. It hasn't shown a view count yet.")
    waiting = sorted((next_read(r)[1], next_read(r)[0], r) for r in now if r["format"] == "Long video" and next_read(r)) if longs else []
    if waiting:
        when, days, r = waiting[0]
        out.append(f"How “{r['post']}” really did. Its {days}-day numbers are due on {m.day(when)}.")
    return out


def views_needed(hours, seconds):
    return hours * 3600 / seconds


def paces(seconds):
    """Average watch times to compare: today's, then the next whole minutes above it."""
    if not seconds:
        return []
    following = int(seconds // 60) + 1
    return [seconds] + [60 * k for k in (following, following + 1)]
