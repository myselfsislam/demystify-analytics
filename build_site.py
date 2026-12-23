"""Turns the Dash app into a static page for GitHub Pages: python build_site.py, then open site/index.html through a web server.
It walks the app's own layout and draws every chart in advance, so both versions show the same thing."""
import hashlib
import json
import shutil
from html import escape
from pathlib import Path

import dash
from dash import dcc
from dash.development.base_component import Component
from plotly.offline import get_plotlyjs

import app

OUT = Path(__file__).resolve().parent / "site"
NAMES = {"className": "class", "htmlFor": "for", "tabIndex": "tabindex"}
VERSION = hashlib.sha256(b"".join((Path(__file__).resolve().parent / "assets" / f).read_bytes() for f in ("style.css", "tabs.js"))).hexdigest()[:8]  # new styles never mix with a cached copy
PLATFORMS = ("All", "YouTube", "Instagram")


def render(node):
    if node is None:
        return ""
    if isinstance(node, (list, tuple)):
        return "".join(map(render, node))
    if not isinstance(node, Component):
        return escape(str(node))
    if isinstance(node, (dash.html.Img, dash.html.Br)):
        attrs = "".join(f' {NAMES.get(k, k)}="{escape(str(v).removeprefix("/") if k == "src" else str(v))}"' for k, v in node.to_plotly_json()["props"].items() if k != "children" and v is not None)
        return f"<{type(node).__name__.lower()}{attrs}>"
    if isinstance(node, dcc.Graph):
        return f'<div id="{node.id}" class="{node.className}"></div>'
    if isinstance(node, dcc.Dropdown):
        options = [o if isinstance(o, dict) else {"label": o, "value": o} for o in node.options]
        return f'<select id="{node.id}">' + "".join(
            f'<option value="{escape(o["value"])}"{" selected" if o["value"] == node.value else ""}>{escape(o["label"])}</option>' for o in options) + "</select>"
    props = {k: v for k, v in node.to_plotly_json()["props"].items() if k != "children" and v is not None}
    if "style" in props:
        props["style"] = ";".join(f"{k}:{v}" for k, v in props["style"].items())
    tag = type(node).__name__.lower()
    attrs = "".join(f' {NAMES.get(k, k)}="{escape(str(v))}"' for k, v in props.items())
    return f"<{tag}{attrs}>{render(getattr(node, 'children', None))}</{tag}>"


SCRIPT = """
const charts = JSON.parse(document.getElementById('charts').textContent);
const pick = (id) => document.getElementById(id).value;
const draw = () => { const f = charts[['metric', 'platform', 'axis'].map(pick).join('|')]; Plotly.react('history', f.data, f.layout, {displayModeBar: false, responsive: true}); };
['metric', 'platform', 'axis'].forEach((id) => document.getElementById(id).addEventListener('change', draw));
draw();
const stale = document.getElementById('stale'), old = Math.floor((Date.now() - Date.parse(stale.dataset.checked)) / 864e5);
stale.textContent = old > 2 ? `These numbers are ${old} days old.` : '';
"""


def page():
    charts = {f"{k}|{p}|{a}": json.loads(app.history(k, p, a).to_json()) for k in app.METRICS for p in PLATFORMS for a in app.AXES}
    data = json.dumps(charts, separators=(",", ":")).replace("<", "\\u003c")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>{escape(app.app.title)}</title><link rel="icon" href="assets/logo.png"><link rel="stylesheet" href="assets/style.css?v={VERSION}"></head><body>'
            f'{render(app.layout())}<script id="charts" type="application/json">{data}</script><script src="assets/tabs.js?v={VERSION}"></script><script src="plotly.min.js"></script><script>{SCRIPT}</script></body></html>')


if __name__ == "__main__":
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    (OUT / "index.html").write_text(page(), encoding="utf-8")
    (OUT / "plotly.min.js").write_text(get_plotlyjs(), encoding="utf-8")
    shutil.copytree(Path(__file__).resolve().parent / "assets", OUT / "assets", ignore=shutil.ignore_patterns(".*"))
    print("built", OUT)
