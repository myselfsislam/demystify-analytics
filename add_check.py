"""Save one day's numbers. Usage: python3 add_check.py numbers.json [--dir FOLDER]
numbers.json: {"posts": [...], "channel": [...], "traffic": [...]}, rows keyed by the CSV column names, all with one checked_on.
Running it again for the same date replaces that date's rows. Older dates are never touched. Unknown numbers: leave out.
Then: python3 add_check.py --docs POSTS_URL CHANNEL_URL TRAFFIC_URL writes the dashboard's dataset files to build/."""
import csv, datetime, json, re, sys
from pathlib import Path
args = sys.argv[1:]
D = Path(__file__).resolve().parent
if "--dir" in args:
    i = args.index("--dir"); D = Path(args[i + 1]); del args[i:i + 2]
FILES = ("posts", "channel", "traffic")
TEXT = {"checked_on", "post_id", "post", "platform", "format", "url", "published_on", "source", "traffic_source"}
NEED = {"posts": ("post_id", "post", "platform", "format", "url", "published_on", "source"), "channel": ("platform", "source"), "traffic": ("post_id", "format", "traffic_source", "share_pct")}
if args[:1] == ["--docs"]:
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert len(args) == 4 and all(re.fullmatch(r"/_blob/\w+", u) for u in args[1:]), "need three /_blob/ urls"
    (D / "build").mkdir(exist_ok=True)
    for n, u in zip(FILES, args[1:]):
        (D / "build" / f"{n}-update.json").write_text(json.dumps({"source": {"url": u}, "updated": {"at": now, "by": "Claude"}}))
    sys.exit(0)
new = json.loads(Path(args[0]).read_text())
dates = {r.get("checked_on") for n in FILES for r in new.get(n, [])}
assert len(dates) == 1, f"expected one checked_on date, got {dates}"
day = dates.pop(); datetime.date.fromisoformat(day)
assert new.get("posts"), "no posts: nothing saved"
out = {}
for n in FILES:
    with open(D / f"{n}.csv", newline="") as f:
        rd = csv.DictReader(f); head = rd.fieldnames; old = list(rd)
    rows = new.get(n, [])
    for r in rows:
        assert not set(r) - set(head), f"{n}: unknown columns {set(r) - set(head)}"
        assert all(r.get(k) not in (None, "") for k in NEED[n]), f"{n}: a required column is missing in {r}"
        for k, v in r.items():
            if k not in TEXT and v not in (None, ""):
                assert isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0, f"{n}.{k} must be a plain number, got {v!r}"
    if n == "posts":
        before = {r["post_id"] for r in old if r["checked_on"] < day}
        gone = before - {r["post_id"] for r in rows}
        assert not gone, f"posts missing from this check: {gone}"
        for r in rows:
            prev = [int(o["views"]) for o in old if o["post_id"] == r["post_id"] and o["checked_on"] < day and o["views"]]
            if prev and r.get("views") is not None and r["views"] < prev[-1]: print(f"WARNING: {r['post_id']} views fell from {prev[-1]} to {r['views']}")
    # Same-day traffic or channel rows stay if this run could not read them.
    keep = [o for o in old if o["checked_on"] != day or not rows]
    out[n] = (head, keep + rows)
for n, (head, rows) in out.items():
    tmp = D / f"{n}.csv.tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, head, lineterminator="\n"); w.writeheader(); w.writerows(rows)
    tmp.replace(D / f"{n}.csv")
print("saved", day, {n: len(new.get(n, [])) for n in FILES})
