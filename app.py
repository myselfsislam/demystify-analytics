"""Demystify This analytics, built with Plotly Dash. Run: python app.py, then open http://127.0.0.1:8050"""
import os

import plotly.graph_objects as go
from dash import Dash, Input, Output, dcc, html

import metrics as m

METRICS = {"views": ("Views", ""), "impressions": ("Times shown", ""), "ctr_pct": ("Click rate", "%"), "avg_pct_watched": ("Watched on average", "%"),
           "watch_hours": ("Watch hours", ""), "likes": ("Likes", "")}
COLUMNS = [("views", "Views", ""), ("avg_pct_watched", "Watched on average", "%"), ("stayed_pct", "Stayed to watch", "%"), ("impressions", "Times shown", ""),
           ("ctr_pct", "Clicked", "%"), ("likes", "Likes", ""), ("comments", "Comments", ""), ("shares", "Shares", ""), ("saves", "Saves", "")]
COLOURS = ["#1f6fd6", "#d9560b", "#0f8a6a", "#8a4fc7", "#b0307a", "#6b7280"]
GOAL_SUBSCRIBERS, GOAL_HOURS = 500, 3000

app = Dash(__name__, title="Demystify This analytics")
server = app.server  # for a web host: gunicorn app:server


def card(name, value, note):
    return html.Div([html.Span(name, className="muted"), html.Span(value, className="big"), html.Span(note, className="muted")], className="card")


def bar(name, value, share, colour):
    return html.Div([html.Div([html.Span(name), html.B(value)], className="bar-label"),
                     html.Div(html.Div(className="fill", style={"width": f"{min(100, share)}%", "background": colour}), className="track")], className="bar")


def traffic(rows, colour):
    return [bar(r["traffic_source"], m.fmt(r["share_pct"], "%"), r["share_pct"], colour) for r in rows] or [html.P("No data yet.", className="muted")]


def layout():
    """Built on each page load, so new CSV rows show after a refresh."""
    posts, channel, sources = m.read("posts"), m.read("channel"), m.read("traffic")
    now = m.latest(posts)
    youtube, instagram = [r for r in now if r["platform"] == "YouTube"], [r for r in now if r["platform"] == "Instagram"]
    longs = [r for r in youtube if r["format"] == "Long video"]
    top = longs[0] if longs else None
    yt, ig = m.channel_now(channel, "YouTube"), m.channel_now(channel, "Instagram")
    subs, hours = yt.get("followers"), m.total(longs, "watch_hours")
    table = html.Table([
        html.Thead(html.Tr([html.Th("Type"), html.Th("Post")] + [html.Th(name) for _, name, _ in COLUMNS])),
        html.Tbody([html.Tr([html.Td(r["format"]), html.Td(html.A(r["post"], href=r["url"], target="_blank", rel="noopener"))]
                            + [html.Td(m.fmt(r[key], unit)) for key, _, unit in COLUMNS]) for r in now])])
    return html.Main([
        html.Header([html.H1("Demystify This: channel analytics"),
                     html.P(f"YouTube has {m.fmt(m.total(youtube, 'views'))} views and Instagram has {m.fmt(m.total(instagram, 'likes'))} likes so far. "
                            f"Numbers were read on {m.day(max(r['checked_on'] for r in posts), year=True)}.")]),
        html.Section([card("YouTube views", m.fmt(m.total(youtube, "views")), "All videos, since published"),
                      card("YouTube subscribers", m.fmt(subs), "Total"),
                      card("YouTube watch hours", m.fmt(yt.get("watch_hours_28d")), "Last 28 days"),
                      card("Instagram followers", m.fmt(ig.get("followers")), "Total")], className="cards"),
        html.Section([html.H2("What to fix first: the newest long video"),
                      html.P(f"YouTube showed it {m.fmt(top['impressions'])} times, and {m.fmt(top['ctr_pct'], '%')} of those led to a click. "
                             f"Viewers watched {m.fmt(top['avg_pct_watched'], '%')} of it on average.") if top else None,
                      html.P(m.advice(top))], className="card"),
        html.Section([html.H2("Every post, latest numbers"),
                      html.P("A dash means the platform doesn't show that number, or it wasn't collected.", className="muted"),
                      html.Div(table, className="scroll", tabIndex=0, role="region", **{"aria-label": "Latest numbers for every post"})], className="card"),
        html.Section([html.H2("Change over time"),
                      html.Div([html.Div([html.Label("Number", htmlFor="metric"),
                                          dcc.Dropdown(id="metric", options=[{"label": n, "value": k} for k, (n, _) in METRICS.items()], value="views", clearable=False)]),
                                html.Div([html.Label("Platform", htmlFor="platform"),
                                          dcc.Dropdown(id="platform", options=["All", "YouTube", "Instagram"], value="All", clearable=False)])], className="controls"),
                      dcc.Graph(id="history", config={"displayModeBar": False}),
                      html.P("The 22 December check used public counts, which can lag.", className="muted")], className="card"),
        html.Section([html.Div([html.H2("How viewers found the newest long video"), html.P("Share of views, rounded by YouTube.", className="muted"),
                                *traffic(m.newest_traffic(sources, "Long video"), COLOURS[0])], className="card"),
                      html.Div([html.H2("How viewers found the newest Short"), html.P("Share of views, rounded by YouTube.", className="muted"),
                                *traffic(m.newest_traffic(sources, "Short"), COLOURS[1])], className="card"),
                      html.Div([html.H2("Distance to the first income gate"),
                                html.P("YouTube memberships and Super Thanks also need 3 uploads in 90 days. Ads need more.", className="muted"),
                                bar("Subscribers", f"{m.fmt(subs)} of {GOAL_SUBSCRIBERS:,}", 100 * (subs or 0) / GOAL_SUBSCRIBERS, COLOURS[2]),
                                bar("Long-video watch hours in a year", f"{m.fmt(hours)} of {GOAL_HOURS:,}", 100 * (hours or 0) / GOAL_HOURS, COLOURS[2])],
                               className="card")], className="cards wide")])


app.layout = layout


@app.callback(Output("history", "figure"), Input("metric", "value"), Input("platform", "value"))
def history(metric, platform):
    name, unit = METRICS.get(metric, METRICS["views"])
    metric = metric if metric in METRICS else "views"
    posts = m.read("posts")
    ids = list(dict.fromkeys(r["post_id"] for r in posts))
    fig = go.Figure()
    for i, post in enumerate(ids):  # colour follows the post, so filtering never recolours a line
        rows = sorted((r for r in posts if r["post_id"] == post and r[metric] is not None and platform in (None, "All", r["platform"])), key=lambda r: r["checked_on"])
        if rows:
            fig.add_scatter(x=[r["checked_on"] for r in rows], y=[r[metric] for r in rows], name=m.label(rows[0]), mode="lines+markers",
                            line={"color": COLOURS[i % len(COLOURS)], "width": 2}, marker={"size": 8}, cliponaxis=False, hovertemplate="%{y:,}" + unit)
    if not fig.data:
        fig.add_annotation(text=f"No {name.lower()} recorded here yet", showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper", font={"size": 15})
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
    else:
        days = sorted({x for t in fig.data for x in t.x})
        fig.update_xaxes(type="date", tickformat="%-d %b", showgrid=False, **({"tickvals": days} if len(days) <= 6 else {"nticks": 6}))
        fig.update_yaxes(rangemode="tozero", ticksuffix=unit, gridcolor="rgba(128,128,128,.25)", zeroline=False)
    fig.update_layout(height=320, margin={"l": 48, "r": 16, "t": 12, "b": 36}, hovermode="x unified", showlegend=True, legend={"orientation": "h", "y": -0.18},
                      paper_bgcolor="#fff", plot_bgcolor="#fff", font={"family": "system-ui, sans-serif", "color": "#333"})
    return fig


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8050)))
