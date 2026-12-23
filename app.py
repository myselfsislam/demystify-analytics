"""Demystify This analytics, built with Plotly Dash. Run: python app.py, then open http://127.0.0.1:8050"""
import os
from datetime import date

import plotly.graph_objects as go
from dash import Dash, Input, Output, dcc, html

import dots
import insights
import metrics as m

METRICS = {"views": ("Views", ""), "impressions": ("Times shown", ""), "ctr_pct": ("Click rate", "%"), "avg_pct_watched": ("Watched on average", "%"),
           "watch_hours": ("Watch hours", ""), "likes": ("Likes", "")}
COLUMNS = [("views", "Views", ""), ("avg_pct_watched", "Watched on average", "%"), ("stayed_pct", "Stayed to watch", "%"), ("impressions", "Times shown", ""),
           ("ctr_pct", "Clicked", "%"), ("likes", "Likes", ""), ("comments", "Comments", ""), ("shares", "Shares", ""), ("saves", "Saves", "")]
AXES = {"date": "Date", "age": "Days since posting"}
COLOURS = ["#009082", "#d9573f", "#4167b8", "#b97f00", "#9a4c94", "#5c8a26"]  # brand colours, checked for colour-blind readers
DASHES = ["solid", "dot", "dash", "longdashdot"]  # when the colours run out, the line style tells posts apart
SHEET, INK, SOFT = "#fffdf8", "#2a2522", "#665d56"
# Each gate: subscribers, long-video watch hours in a year. Source: section 9 of the manager profile.
GATES = [("Fan funding", 500, 3000), ("Ads", 1000, 8000)]

app = Dash(__name__, title="Demystify This analytics", meta_tags=[{"name": "viewport", "content": "width=device-width,initial-scale=1"}])
server = app.server  # for a web host: gunicorn app:server


def picture(post, **props):
    """The post's own image from assets/posts, or a plain paper card with its type."""
    name = f"posts/{post['post_id']}.jpg"
    if os.path.isfile(m.HERE / "assets" / name):
        return html.Img(src=app.get_asset_url(name), alt="", **props)
    return html.Div(post["format"], className="no-picture")


def link(post):
    return html.A(post["post"], href=post["url"], target="_blank", rel="noopener")


def hero(video):
    if not video:
        return html.Section(html.H1("The first long video is on its way"), className="hero")
    clicks = m.clicks(video)
    if clicks is None:
        story = [html.H1(f"{m.fmt(video['views'])} views so far"), html.P("YouTube hasn't shown how often it offered this video yet.")]
    else:
        step = dots.per_dot(video["impressions"])
        story = [html.H1(f"Shown {m.fmt(video['impressions'])} times. Clicked about {m.fmt(clicks)}."),
                 html.Img(src=dots.field(video["impressions"], clicks), className="dots",
                          alt=f"A field of dots, one for every {'time' if step == 1 else f'{step} times'} YouTube showed the video. About {clicks} clicks are lit up."),
                 html.P([f"Each dot is {'one time' if step == 1 else f'{step} times'} YouTube showed the video. ", html.Span(className="key"), " Yellow dots are clicks."],
                        className="caption")]
    return html.Section([html.Div([picture(video, className="cutout"), html.P(["Newest long video", html.Br(), link(video)])], className="hero-video"),
                         html.Div(story, className="hero-story")], className="hero")


def diagnosis(video):
    if not video:
        return None
    rate, watched = video["ctr_pct"], video["avg_pct_watched"]
    fix, read = insights.focus(video), insights.next_read(video)
    low, high = insights.chance_range(rate, video["impressions"]) if rate is not None and video["impressions"] else (None, None)
    gauge = html.Div([html.Div(className="band", style={"left": "20%", "width": "80%"}),
                      html.Div(className="chance", style={"left": f"{min(low, 10) * 10:.1f}%", "width": f"{(high - low) * 10:.1f}%"}) if low is not None and high <= 10 else None,
                      html.Div(className="pin", style={"left": f"{min(rate, 10) * 10}%"}) if rate is not None else None], className="gauge")
    return html.Section([
        html.Div([html.H2("Do people click?"), html.P(m.fmt(rate, "%"), className="figure"), gauge,
                  html.Div([html.Span("0%"), html.Span("2%", style={"left": "20%"}), html.Span("10%", style={"left": "100%"})], className="scale"),
                  html.P("The green band is where about half of all YouTube channels and videos sit."
                         + (f" The outlined part, {insights.one(low)}% to {insights.one(high)}%, is where the real rate probably is, allowing for luck." if low is not None and high <= 10 else ""), className="soft")]),
        html.Div([html.H2("Do they stay?"), html.P(m.fmt(watched, "%"), className="figure"),
                  html.Div(html.Div(className="fill", style={"width": f"{watched or 0}%", "background": COLOURS[0]}), className="gauge"),
                  html.Div([html.Span("0:00"), html.Span(m.clock(video["length_s"]), style={"left": "100%"})], className="scale"),
                  html.P(f"The average viewer watches {m.clock(video['avg_watch_s'])} of {m.clock(video['length_s'])}.", className="soft")]),
        html.Div([html.H2(f"What to fix first: {fix['title'][0].lower() + fix['title'][1:]}"), *[html.P(fix[k]) for k in ("why", "worth") if fix[k]],
                  html.P(html.B(f"Judge it on {m.day(read[1])}, day {read[0]}.")) if read else None], className="note")], className="sheet diagnosis")


KINDS = {"good": "Going well", "fix": "Needs work", "watch": "Keep an eye on"}


def findings(posts, sources, video):
    found, unknown, fix = insights.findings(posts, sources), insights.gaps(posts), insights.focus(video)
    if fix["title"] in insights.PROBLEMS:
        found.insert(0, insights.finding("fix", f"Fix first: {fix['title'][0].lower() + fix['title'][1:]}", " ".join(fix[k] for k in ("why", "worth", "sure") if fix[k]), "Weakest step"))
    return html.Section([
        html.Div([html.H2("What the numbers say"),
                  html.Ul([html.Li([html.P([html.Span(KINDS[f["kind"]], className=f"tag {f['kind']}"), html.Span(f["sure"], className="soft")], className="tags"),
                                    html.H3(f["title"]), html.P(f["detail"])]) for f in found], className="findings")
                  if found else html.P("Nothing stands out yet.", className="soft")]),
        html.Div([html.H2("What we can't tell yet"), html.Ul([html.Li(u) for u in unknown])], className="unknown") if unknown else None],
        className="sheet insights" if unknown else "sheet")


def total(name, value, note):
    return html.Div([html.Dt(name), html.Dd([html.Span(value, className="figure"), html.Span(note, className="soft")])])


def moved(posts, platform, key):
    by, since = m.change(posts, platform, key)
    return "Since published" if by is None else f"{'+' if by >= 0 else '−'}{m.fmt(abs(by))} since {m.day(since)}"


def post_card(r):
    facts = [("Views", m.fmt(r["views"])), ("Watched", m.fmt(r["avg_pct_watched"], "%")), ("Likes", m.fmt(r["likes"]))]
    read = insights.next_read(r)
    when = f"Day {insights.age(r)}" + (f", judge on {m.day(read[1])}" if read else ", both reads done")
    return html.Article([html.Div(picture(r, className="cutout"), className="frame wide" if r["format"] == "Long video" else "frame"),
                         html.Div([html.H3(link(r)), html.P(f"{r['platform']} {r['format'].replace('Long', 'long')}, {m.day(r['published_on'])}", className="soft"),
                                   html.P(when, className="soft"),
                                   html.Dl([html.Div([html.Dt(k), html.Dd(v)]) for k, v in facts])])], className="post")


def traffic(title, rows, colour):
    return html.Div([html.H3(title), *([html.Div([html.Div([html.Span(r["traffic_source"]), html.B(m.fmt(r["share_pct"], "%"))], className="bar-label"),
                                                 html.Div(style={"width": f"{r['share_pct']}%", "background": colour}, className="bar")]) for r in rows]
                                       or [html.P("No data yet.", className="soft")])])


def road(name, value, index):
    end = GATES[-1][index]
    return html.Div([html.Div([html.H3(name), html.P([html.B(m.fmt(value)), f" of {GATES[0][index]:,} for the first gate"])], className="road-top"),
                     html.Div([html.Div(className="fill", style={"width": f"{min(100, 100 * (value or 0) / end)}%", "background": COLOURS[0]}),
                               *[html.Div(className="post-mark", style={"left": f"{100 * g[index] / end:g}%"}) for g in GATES]], className="gauge"),
                     html.Div([html.Span("0"), *[html.Span([g[0], html.Br(), f"{g[index]:,}"], style={"left": f"{100 * g[index] / end:g}%"}) for g in GATES]], className="scale")])


def pace(video):
    """How many views the watch-hour gates take, at today's average and at longer ones."""
    rows = insights.paces(video["avg_watch_s"]) if video else []
    if not rows:
        return None
    return html.Div([html.H3("Holding people longer shortens the road"),
                     html.Div(html.Table([html.Thead(html.Tr([html.Th("Average time watched")] + [html.Th(f"Views for {g[2]:,} hours") for g in GATES])),
                                          html.Tbody([html.Tr([html.Td(m.clock(s) + (" (newest long video)" if n == 0 else ""))]
                                                              + [html.Td(insights.about(insights.views_needed(g[2], s))) for g in GATES]) for n, s in enumerate(rows)])]),
                              className="scroll", tabIndex=0, role="region", **{"aria-label": "Views needed for each watch-hour gate"})], className="pace")


def picker(name, key, options):
    first = next(iter(options))
    return html.Div([html.Label(name, htmlFor=key), dcc.Dropdown(id=key, options=[{"label": n, "value": k} for k, n in options.items()], value=first, clearable=False)])


def layout():
    """Built on each page load, so new CSV rows show after a refresh."""
    posts, channel, sources = m.read("posts"), m.read("channel"), m.read("traffic")
    now = m.latest(posts)
    youtube, longs = [r for r in now if r["platform"] == "YouTube"], [r for r in now if r["format"] == "Long video"]
    top = longs[0] if longs else None
    checked = max(r["checked_on"] for r in posts)
    at = m.read_time(posts, checked)
    yt, ig = m.channel_now(channel, "YouTube"), m.channel_now(channel, "Instagram")
    table = html.Table([
        html.Thead(html.Tr([html.Th("Type"), html.Th("Post")] + [html.Th(name) for _, name, _ in COLUMNS])),
        html.Tbody([html.Tr([html.Td(r["format"]), html.Td(link(r))] + [html.Td(m.fmt(r[key], unit)) for key, _, unit in COLUMNS]) for r in now])])
    chart = html.Section([
        html.Div([html.H2("Change over time"),
                  html.Div([picker("Number", "metric", {k: n for k, (n, _) in METRICS.items()}), picker("Platform", "platform", {p: p for p in ("All", "YouTube", "Instagram")}),
                            picker("Line up by", "axis", AXES)], className="controls")], className="chart-top"),
        dcc.Graph(id="history", config={"displayModeBar": False}, responsive=True, className="chart"),
        html.P("The 22 December check used public counts, which can lag.", className="soft")], className="sheet chart-sheet")
    tabs = {
        "Overview": [hero(top), diagnosis(top),
                     html.Dl([total("YouTube views", m.fmt(m.total(youtube, "views")), moved(posts, "YouTube", "views")),
                              total("YouTube subscribers", m.fmt(yt.get("followers")), "Total"),
                              total("YouTube watch hours", m.fmt(yt.get("watch_hours_28d")), "Last 28 days"),
                              total("Instagram followers", m.fmt(ig.get("followers")), "Total")], className="totals")],
        "Insights": findings(posts, sources, top),
        "Posts": html.Section([html.H2("Every post"), html.Div([post_card(r) for r in now], className="posts")], className="plain"),
        "Trends": html.Div([chart, html.Section([html.H2("How viewers found them"),
                                                 html.Div([traffic("Newest long video", m.newest_traffic(sources, "Long video"), COLOURS[0]),
                                                           traffic("Newest Short", m.newest_traffic(sources, "Short"), COLOURS[1])], className="stack"),
                                                 html.P("Share of views. YouTube rounds these, so they may not reach 100%.", className="soft")], className="sheet")], className="pair"),
        "Income": html.Section([html.H2("The road to income"),
                                html.Div([road("Subscribers", yt.get("followers"), 1), road("Long-video watch hours in a year", m.total(longs, "watch_hours"), 2)], className="two"), pace(top),
                                html.P("Fan funding means memberships and Super Thanks, and also needs 3 uploads in 90 days. The ads gate is YouTube's rule from 1 February 2027. "
                                       "Shorts views offer another way through both gates.", className="soft")], className="sheet"),
        "All numbers": html.Section([html.H2("All numbers"), html.Div(table, className="scroll", tabIndex=0, role="region", **{"aria-label": "Latest numbers for every post"}),
                                     html.P("A dash means the platform doesn't show that number, or it wasn't collected.", className="soft"),
                                     html.H3("Where the numbers come from"), html.Ul([html.Li(f"{m.label(r)}: {m.plain(r['source'])}") for r in now], className="soft sources")], className="plain")}
    slug = lambda name: name.lower().replace(" ", "-")
    return html.Div([
        html.Header([html.Img(src=app.get_asset_url("logo.png"), alt="", width=44, height=44), html.P("Demystify This analytics", className="wordmark"),
                     html.Nav([html.A(name, href=f"#{slug(name)}") for name in tabs], className="tabs", **{"aria-label": "Sections"}),
                     html.P([f"Updated {m.day(checked, year=True)}{f', {at} GMT' if at else ''}. ", html.B(m.stale(checked, date.today()), id="stale", **{"data-checked": checked})], className="updated")]),
        html.Main([html.Div(content, id=f"tab-{slug(name)}", className="panel on" if name == "Overview" else "panel") for name, content in tabs.items()])], className="page")


app.layout = layout


@app.callback(Output("history", "figure"), Input("metric", "value"), Input("platform", "value"), Input("axis", "value"))
def history(metric, platform, axis="date"):
    metric = metric if metric in METRICS else "views"
    name, unit = METRICS[metric]
    posts = m.read("posts")
    fig = go.Figure()
    for i, post in enumerate(dict.fromkeys(r["post_id"] for r in posts)):  # colour follows the post, so filtering never recolours a line
        rows = sorted((r for r in posts if r["post_id"] == post and r[metric] is not None and platform in (None, "All", r["platform"])), key=lambda r: r["checked_on"])
        if rows:
            fig.add_scatter(x=[insights.age(r) if axis == "age" else r["checked_on"] for r in rows], y=[r[metric] for r in rows], name=m.label(rows[0]), mode="lines+markers", cliponaxis=False,
                            line={"color": COLOURS[i % len(COLOURS)], "width": 2.5, "dash": DASHES[i // len(COLOURS) % len(DASHES)]}, marker={"size": 11, "line": {"color": SHEET, "width": 2}}, hovertemplate="%{y:,}" + unit)
    if not fig.data:
        fig.add_annotation(text=f"No {name.lower()} recorded here yet", showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper", font={"size": 17})
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
    else:
        days = sorted({x for t in fig.data for x in t.x})
        ticks = {"tickvals": days} if len(days) <= 6 else {"nticks": 6}
        fig.update_xaxes(showgrid=False, ticklabelstandoff=8, **ticks, **({"title": {"text": "Days since posting", "standoff": 6}} if axis == "age" else {"type": "date", "tickformat": "%-d %b"}))
        fig.update_yaxes(rangemode="tozero", ticksuffix=unit, gridcolor="#e8e1d6", zeroline=False, nticks=5)
    fig.update_layout(autosize=True, margin={"l": 48, "r": 16, "t": 12, "b": 60 if axis == "age" else 36}, hovermode="x unified", showlegend=True, legend={"orientation": "h", "y": -0.2},
                      hoverlabel={"bgcolor": SHEET, "bordercolor": "#d5ccbf", "font": {"color": INK}}, paper_bgcolor=SHEET, plot_bgcolor=SHEET,
                      font={"family": "Fredoka, system-ui, sans-serif", "size": 14, "color": SOFT})
    return fig


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8050)))
