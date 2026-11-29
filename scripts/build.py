#!/usr/bin/env python3
"""Build the profile README artwork from live GitHub data.

Evcerything is drawn as SVG so it stays sharp, themes with the page and is
generated from the real profile instead of hand-copied numbers.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

USER = "Lore11-P"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
CACHE = ROOT / ".cache"

SANS = "ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"

LANG_COLOR = {
    "Python": "#3572A5", "C++": "#f34b7d", "Rust": "#dea584",
    "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "C": "#555555",
    "HTML": "#e34c26", "CSS": "#563d7c", "Shell": "#89e051", "Go": "#00ADD8",
}


# ---------------------------------------------------------------- fetch ----
def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "readme-build"})
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=45) as res:
        return res.read()


def fetch(name: str, url: str, refresh: bool) -> bytes:
    CACHE.mkdir(exist_ok=True)
    path = CACHE / name
    if path.exists() and not refresh:
        return path.read_bytes()
    try:
        data = get(url)
    except Exception as exc:  # offline: fall back to whatever we cached before
        if path.exists():
            print(f"! {name}: {exc} (using cache)")
            return path.read_bytes()
        raise
    path.write_bytes(data)
    return data


def parse_days(html: str) -> list[tuple[date, int, int]]:
    tips = dict(re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>(.*?)</tool-tip>', html, re.S))
    days = []
    for td in re.findall(r"<td[^>]*>", html):
        if "data-date" not in td:
            continue
        attr = lambda k: (re.search(k + r'="([^"]*)"', td) or [None, ""])[1]
        text = tips.get(attr("id"), "")
        found = re.match(r"(\d+|No) contributions?", text.strip())
        count = 0
        if found and found.group(1) != "No":
            count = int(found.group(1))
        days.append((date.fromisoformat(attr("data-date")), int(attr("data-level")), count))
    days.sort()
    return days


def palette_lookup(days):
    """Group the daily calendar into Sunday-based weeks of 7 slots."""
    start = days[0][0] - timedelta(days=(days[0][0].weekday() + 1) % 7)
    weeks = [[None] * 7 for _ in range((days[-1][0] - start).days // 7 + 1)]
    for day, level, count in days:
        weeks[(day - start).days // 7][(day.weekday() + 1) % 7] = (day, level, count)
    return weeks


# -------------------------------------------------------------- helpers ----
def esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))


def mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def shade(color: str, factor: float) -> str:
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{min(255, round(c * factor)):02x}" for c in rgb)


def hsl(h: float, s: float, l: float) -> str:
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = l - c / 2
    r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h // 60) % 6]
    return "#" + "".join(f"{round((v + m) * 255):02x}" for v in (r, g, b))


def svg(width: int, height: int, body: str, label: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{esc(label)}">'
            f'<title>{esc(label)}</title>{body}</svg>\n')


def identicon(name: str, x: int, y: int, size: int = 120, radius: int = 18) -> str:
    """Deterministic 5x5 mirrored pattern, like the little repo tiles."""
    digest = hashlib.md5(name.encode()).digest()
    hue = 196 + digest[0] / 255 * 78
    fg = hsl(hue, 0.70, 0.60)
    bg = hsl(hue, 0.55, 0.13)
    cell = size / 5
    pad = cell * 0.14
    body = [f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{radius}" fill="{bg}"/>']
    for row in range(5):
        for col in range(3):
            if digest[1 + row * 3 + col] % 2:
                for c in {col, 4 - col}:
                    body.append(
                        f'<rect x="{x + c * cell + pad:.1f}" y="{y + row * cell + pad:.1f}" '
                        f'width="{cell - pad * 2:.1f}" height="{cell - pad * 2:.1f}" rx="3" fill="{fg}"/>')
    return "".join(body)


def wrap(text: str, width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return lines[:2]


# ----------------------------------------------------------- city card ----
def city_card(weeks, total, active, busiest, stamp, span=53) -> str:
    weeks = weeks[-span:]
    ax, ay = 9.6, 4.8
    top_h = 128
    period = "the last year" if span >= 52 else f"the last {round(span / 4.345)} months"

    def draw(i, j, h=0.0):
        return ((i - j) * ax, (i + j) * ay - h)

    # every day that has something to show, in painter's order
    cells = sorted(((i, j, c[2]) for i, week in enumerate(weeks)
                    for j, c in enumerate(week) if c and c[2] > 0),
                   key=lambda c: c[0] + c[1])
    peak = max((c[2] for c in cells), default=1) or 1

    def height(count):
        return 10 + (top_h - 10) * (count / peak) ** 0.62

    # auto-fit the whole year inside the right half of the card
    pts = []
    for i, week in enumerate(weeks):
        for j, cell in enumerate(week):
            if not cell:
                continue
            x, y = draw(i, j)
            pts += [(x - ax, y), (x + ax, y), (x, y - ay - height(cell[2])), (x, y + ay)]
    if not pts:
        pts = [(-ax, -ay), (ax, ay)]
    min_x = min(p[0] for p in pts)
    max_x = max(p[0] for p in pts)
    min_y = min(p[1] for p in pts)
    max_y = max(p[1] for p in pts)
    area = (566, 96, 1176, 552)
    scale = min((area[2] - area[0]) / (max_x - min_x),
                (area[3] - area[1]) / (max_y - min_y), 3.0)
    tx = (area[0] + area[2]) / 2 - (min_x + max_x) / 2 * scale
    ty = (area[1] + area[3]) / 2 - (min_y + max_y) / 2 * scale

    out = [
        '<rect width="1200" height="600" rx="24" fill="#0d1117"/>',
        '<rect x="1" y="1" width="1198" height="598" rx="23" fill="none" stroke="#262c36"/>',
        # text column
        f'<text x="56" y="74" font-family="{MONO}" font-size="17" letter-spacing="2.5" '
        'fill="#3fb950">&gt; CONTRIBUTION CITY</text>',
        f'<text x="54" y="226" font-family="{SANS}" font-size="92" font-weight="700" '
        f'fill="#e6edf3" letter-spacing="-2">{total:,}</text>',
        f'<text x="56" y="268" font-family="{SANS}" font-size="20" fill="#8b949e">'
        f'contributions in {period}</text>',
        f'<text x="56" y="338" font-family="{SANS}" font-size="19" fill="#7d8590">'
        f'<tspan font-weight="700" fill="#e6edf3">{active}</tspan> active days</text>',
        f'<text x="56" y="372" font-family="{SANS}" font-size="19" fill="#7d8590">'
        f'<tspan font-weight="700" fill="#e6edf3">{busiest}</tspan> busiest day</text>',
        # footer
        f'<text x="56" y="528" font-family="{SANS}" font-size="18" font-weight="600" '
        f'fill="#e6edf3">@{USER}</text>',
        f'<text x="56" y="552" font-family="{MONO}" font-size="12.5" fill="#7d8590">'
        f'isometric view &#183; last {span} weeks &#183; rebuilt {stamp}</text>',
        f'<g transform="translate({tx:.2f} {ty:.2f}) scale({scale:.4f})">',
    ]

    # the whole year as a raised plate, empty days included
    i0, i1, j0, j1 = 0, len(weeks) - 1, 0, 6
    N = ((i0 - j0) * ax, (i0 + j0) * ay - ay)
    E = ((i1 - j0) * ax + ax, (i1 + j0) * ay)
    S = ((i1 - j1) * ax, (i1 + j1) * ay + ay)
    W = ((i0 - j1) * ax - ax, (i0 + j1) * ay)
    depth = 13
    side_l = [(W, S, (S[0], S[1] + depth), (W[0], W[1] + depth)),
              (S, E, (E[0], E[1] + depth), (S[0], S[1] + depth))]
    for k, face in enumerate(side_l):
        out.append("<path d=\"M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in face)
                   + f"Z\" fill=\"{'#121820' if k else '#171e27'}\"/>")
    for i, week in enumerate(weeks):
        for j, cell in enumerate(week):
            if not cell:
                continue
            x, y = draw(i, j)
            fill = "#2f3a49" if (i // 4) % 2 else "#293342"
            out.append(f'<path d="M{x:.1f} {y - ay:.1f}L{x + ax:.1f} {y:.1f}'
                       f'L{x:.1f} {y + ay:.1f}L{x - ax:.1f} {y:.1f}Z" fill="{fill}"/>')

    # columns
    for i, j, count in cells:
        h = height(count)
        top = mix("#57cbae", "#b7f6e5", min(1.0, h / top_h))
        left, right = mix(top, "#093f36", 0.30), mix(top, "#062b25", 0.46)
        x, y = draw(i, j)
        yt = y - h
        out.append(
            f'<path d="M{x:.1f} {yt - ay:.1f}L{x + ax:.1f} {yt:.1f}L{x:.1f} {yt + ay:.1f}'
            f'L{x - ax:.1f} {yt:.1f}Z" fill="{top}"/>'
            f'<path d="M{x - ax:.1f} {yt:.1f}L{x:.1f} {yt + ay:.1f}L{x:.1f} {y + ay:.1f}'
            f'L{x - ax:.1f} {y:.1f}Z" fill="{left}"/>'
            f'<path d="M{x + ax:.1f} {yt:.1f}L{x:.1f} {yt + ay:.1f}L{x:.1f} {y + ay:.1f}'
            f'L{x + ax:.1f} {y:.1f}Z" fill="{right}"/>')

    out.append("</g>")
    return svg(1200, 600, "".join(out),
               f"{total} GitHub contributions of @{USER} in {period}")


# -------------------------------------------------------------- about -----
def about_card(user, avatar_uri) -> str:
    name = esc(user["name"] or user["login"])
    bio = esc(user["bio"] or "")
    meta = " &#183; ".join([
        esc(user["location"] or ""),
        f'{user["followers"]} followers',
        f'{user["public_repos"]} repositories',
    ]).replace(" &#183;  &#183;", " &#183;")
    lines = wrap(bio, 64)
    out = [
        '<rect width="1200" height="300" rx="24" fill="#0d1117"/>',
        '<rect x="1" y="1" width="1198" height="298" rx="23" fill="none" stroke="#262c36"/>',
        f'<text x="56" y="74" font-family="{MONO}" font-size="17" letter-spacing="2.5" '
        'fill="#3fb950">&gt; ABOUT</text>',
        f'<text x="54" y="140" font-family="{SANS}" font-size="42" font-weight="700" '
        f'fill="#e6edf3" letter-spacing="-0.8">{name}</text>',
    ]
    for n, line in enumerate(lines):
        out.append(f'<text x="56" y="{184 + n * 30}" font-family="{SANS}" font-size="20" '
                   f'fill="#a9b4c0">{esc(line)}</text>')
    out.append(f'<text x="56" y="{246 if len(lines) > 1 else 220}" font-family="{SANS}" '
               f'font-size="17" fill="#7d8590">{meta}</text>')
    out.append('<rect x="988" y="70" width="164" height="164" rx="6" fill="#f0e6d2"/>')
    out.append(f'<image x="998" y="80" width="144" height="144" href="{avatar_uri}" '
               'preserveAspectRatio="xMidYMid slice"/>')
    return svg(1200, 300, "".join(out), f"About {name}")


# ----------------------------------------------------------- projects -----
def projects_header() -> str:
    out = [
        f'<text x="4" y="52" font-family="{MONO}" font-size="24" font-weight="700" '
        'letter-spacing="2.5" fill="#3fb950">&gt; PROJECTS</text>',
        '<path d="M262 44H1200" stroke="#30363d" stroke-width="2" stroke-dasharray="10 10"/>',
    ]
    return svg(1200, 84, "".join(out), "Projects")


def project_card(repo) -> str:
    """One card, drawn alone so the README can wrap it in a link."""
    w, h = 556, 198
    out = [
        f'<rect width="{w}" height="{h}" rx="20" fill="#0d1117"/>',
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="19" fill="none" stroke="#262c36"/>',
        identicon(repo["name"], 28, 39, 120, 18),
        f'<text x="176" y="56" font-family="{MONO}" font-size="21" '
        f'font-weight="700" fill="#e6edf3">{esc(repo["name"])}</text>',
    ]
    for k, line in enumerate(wrap(repo["description"] or "", 46)):
        out.append(f'<text x="176" y="{90 + k * 26}" font-family="{SANS}" '
                   f'font-size="16" fill="#8b949e">{esc(line)}</text>')
    out.append(f'<text x="28" y="176" font-family="{SANS}" font-size="19" '
               f'fill="#7d8590">&#9733; <tspan fill="#3fb950" '
               f'font-weight="700">{repo["stargazers_count"]}</tspan></text>')
    lang = repo["language"] or "Code"
    out.append(f'<circle cx="420" cy="169" r="7" fill="{LANG_COLOR.get(lang, "#8b949e")}"/>')
    out.append(f'<text x="438" y="176" font-family="{SANS}" font-size="17" '
               f'fill="#8b949e">{esc(lang)}</text>')
    return svg(w, h, "".join(out), repo["name"])


def projects_block(repos) -> str:
    """The README row: each card wrapped in a link, because links inside an <img> SVG do nothing."""
    cards = "&nbsp; ".join(
        f'<a href="{repo["html_url"]}"><img src="assets/project-{i}.svg" '
        f'alt="{esc(repo["name"])}" width="49%"></a>'
        for i, repo in enumerate(repos))
    return f'<p align="center">{cards}</p>'


# ---------------------------------------------------------------- hero ----
def hero(user) -> str:
    P = []
    CLIPS = []

    def r(x, y, w, h, fill, rx=0):
        P.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"'
                 + (f' rx="{rx}"' if rx else "") + "/>")

    wall, stripe = "#181c31", "#151930"
    r(0, 0, 1200, 520, wall)
    for x in range(0, 1200, 48):
        r(x, 0, 24, 404, stripe)
    # floor
    r(0, 404, 1200, 116, "#553629")
    for y in range(404, 520, 26):
        r(0, y, 1200, 3, "#452b20")
    for x in range(0, 1200, 160):
        r(x, 404, 4, 116, "#452b20")
    r(0, 396, 1200, 10, "#262038")

    # window, night sky
    r(56, 52, 224, 212, "#2c2946")
    r(72, 68, 192, 180, "#0a1530")
    for sx, sy in [(96, 92), (140, 116), (196, 88), (224, 146), (112, 172),
                   (168, 196), (88, 206), (240, 204)]:
        r(sx, sy, 6, 6, "#dbeafe")
    for sx, sy in [(124, 136), (204, 114), (152, 156), (238, 192), (76, 146)]:
        r(sx, sy, 4, 16, "#2f4fa8")
    r(56, 52, 224, 6, "#3a3660")
    r(56, 258, 224, 6, "#3a3660")
    r(162, 68, 6, 180, "#3a3660")
    r(72, 164, 192, 4, "#2c2946")

    # screen glow on the wall
    P.append('<ellipse cx="620" cy="250" rx="430" ry="250" fill="url(#light)"/>')

    # clock
    P.append('<circle cx="1118" cy="86" r="40" fill="#2c2946"/>')
    P.append('<circle cx="1118" cy="86" r="33" fill="#fbf4e4"/>')
    r(1114, 60, 8, 30, "#2b2436")
    r(1114, 82, 22, 8, "#2b2436")

    # shelf with books
    for shelf_y in (204, 304):
        r(920, shelf_y, 244, 12, "#5a4030")
        r(920, shelf_y + 12, 244, 6, "#402b20")
    for bx, bh, bw, bc in [(934, 56, 30, "#ef4444"), (968, 62, 26, "#38bdf8"),
                           (998, 48, 36, "#22c55e"), (1038, 58, 24, "#f59e0b"),
                           (1066, 52, 30, "#a855f7"), (1100, 60, 26, "#60a5fa")]:
        r(bx, 204 - bh, bw, bh, bc)
        r(bx, 204 - bh, bw, 7, shade(bc, 1.4))
    for i, (bw, bh, bc) in enumerate([(30, 34, "#f59e0b"), (24, 28, "#60a5fa"),
                                      (36, 40, "#e11d48")]):
        r(936 + i * 50, 304 - bh, bw, bh, bc)
    r(1100, 292, 44, 12, "#8fb4c9")

    # monitor
    r(440, 140, 360, 184, "#0f1424")
    r(456, 156, 328, 152, "#070c1a")
    r(440, 140, 360, 8, "#232a45")
    r(456, 156, 328, 24, "#0c1526")
    r(606, 324, 28, 38, "#2a3050")
    r(566, 358, 108, 14, "#1c2238")

    # screen content: the lines type themselves, then the screen clears
    lines = [
        ("$ git log --oneline -5", "#7c8aa5"),
        ("8f2c1a4 feat: media widget", "#34d399"),
        ("2b7e90d fix: pades sign", "#34d399"),
        ("91ac3f0 chore: dwg export", "#34d399"),
        ("0d4e7b2 wip: rip counter", "#fbbf24"),
        ("4a1c9e0 assets: pixel desk", "#7c8aa5"),
    ]
    x0, char_w = 472, 7.5
    widths = [round(len(text) * char_w) + 6 for text, _ in lines]
    for n, (text, color) in enumerate(lines):
        y = 194 + n * 21
        w = widths[n]
        if n == 0:  # the prompt is already there when the page opens
            times, vals = "0;0.95;0.97;1", f"{w};{w};0;0"
        else:       # every commit types itself in
            start, end = 0.02 + 0.09 * (n - 1), 0.075 + 0.09 * (n - 1)
            times, vals = f"0;{start:.3f};{end:.3f};0.95;0.97;1", f"0;0;{w};{w};0;0"
        CLIPS.append(
            f'<clipPath id="ln{n}"><rect x="470" y="{y - 14}" width="{w}" height="19">'
            f'<animate attributeName="width" dur="10s" repeatCount="indefinite" '
            f'keyTimes="{times}" values="{vals}"/></rect></clipPath>')
        P.append(f'<text x="{x0}" y="{y}" clip-path="url(#ln{n})" font-family="{MONO}" '
                 f'font-size="12.5" fill="{color}">{esc(text)}</text>')

    frames = [(0.0, x0 + widths[0], 184.0)]
    for n in range(1, len(lines)):
        y = 194 + n * 21 - 10.0
        start, end = 0.02 + 0.09 * (n - 1), 0.075 + 0.09 * (n - 1)
        frames.append((start - 0.002, frames[-1][1], frames[-1][2]))
        frames.append((start, x0, y))
        frames.append((end, x0 + widths[n] - 4, y))
    frames.append((1.0, frames[-1][1], frames[-1][2]))
    kt = ";".join(f"{t:.4f}" for t, _, _ in frames)
    xs = ";".join(f"{x:.1f}" for _, x, _ in frames)
    ys = ";".join(f"{y:.1f}" for _, _, y in frames)
    P.append(
        f'<rect x="{x0}" y="184" width="8" height="14" fill="#3ddc97">'
        f'<animate attributeName="x" dur="10s" repeatCount="indefinite" keyTimes="{kt}" values="{xs}"/>'
        f'<animate attributeName="y" dur="10s" repeatCount="indefinite" keyTimes="{kt}" values="{ys}"/>'
        '<animate attributeName="opacity" dur="1.1s" repeatCount="indefinite" '
        'keyTimes="0;0.5;0.501;1" values="1;1;0;0"/></rect>')

    # desk
    r(300, 372, 600, 16, "#8b5a2b")
    r(300, 388, 600, 10, "#6b4320")
    r(320, 398, 22, 74, "#5c3c22")
    r(858, 398, 22, 74, "#5c3c22")

    # keyboard + mug
    r(462, 344, 252, 28, "#333c63", 4)
    r(478, 350, 234, 6, "#2f3752")
    r(478, 362, 234, 4, "#171b2b")
    r(812, 322, 52, 50, "#f0b429", 6)
    r(864, 334, 16, 26, "#f0b429", 4)
    r(820, 328, 36, 8, "#fde68a")

    # snake plant
    r(96, 432, 84, 12, "#7c4a28")
    r(104, 444, 68, 60, "#a65a2e")
    r(104, 444, 68, 8, "#c46a35")
    for lx, lh, lw in [(106, 46, 12), (122, 66, 12), (140, 54, 14), (158, 40, 10)]:
        r(lx, 432 - lh, lw, lh, "#3fae6a")
        r(lx, 432 - lh, lw, 5, "#5ed88c")

    # cat
    r(972, 458, 92, 46, "#e3a85b", 12)
    r(1044, 438, 52, 46, "#e3a85b", 12)
    r(1052, 426, 10, 16, "#e3a85b")
    r(1076, 426, 10, 16, "#e3a85b")
    r(1056, 456, 6, 6, "#2b2436")
    r(1080, 456, 6, 6, "#2b2436")
    r(936, 476, 42, 8, "#e3a85b")
    r(968, 476, 44, 6, "#c88c45")
    for tx in (986, 1010, 1034, 1058):
        r(tx, 500, 12, 10, "#d1944b")

    body = (
        '<defs>'
        '<radialGradient id="light" cx="0.5" cy="0.5" r="0.5">'
        '<stop offset="0" stop-color="#3b6cff" stop-opacity="0.14"/>'
        '<stop offset="1" stop-color="#3b6cff" stop-opacity="0"/></radialGradient>'
        '<clipPath id="frame"><rect width="1200" height="520" rx="26"/></clipPath>'
        + "".join(CLIPS) +
        '</defs>'
        '<g clip-path="url(#frame)">' + "".join(P) + "</g>")
    return svg(1200, 520, body, f"Pixel art desk of {user['name'] or USER}")


# ---------------------------------------------------------------- main ----
def main() -> None:
    refresh = "--refresh" in sys.argv or os.environ.get("CI") == "true"
    if "--refresh" in sys.argv:
        refresh = True
    user = json.loads(fetch("user.json", f"https://api.github.com/users/{USER}", refresh))
    repos = json.loads(fetch("repos.json",
                             f"https://api.github.com/users/{USER}/repos?per_page=100&sort=pushed",
                             refresh))
    html = fetch("contributions.html", f"https://github.com/users/{USER}/contributions",
                 refresh).decode("utf-8", "replace")

    days = parse_days(html)
    weeks = palette_lookup(days)
    shown = [cell[2] for week in weeks for cell in week if cell]
    total, active, busiest = sum(shown), sum(1 for c in shown if c), max(shown, default=0)
    stamp = datetime.now().strftime("%Y-%m-%d")

    avatar = fetch("avatar", user["avatar_url"], refresh)
    mime = "image/png" if avatar[:4] == b"\x89PNG" else "image/jpeg"
    avatar_uri = f"data:{mime};base64," + base64.b64encode(avatar).decode()

    picked = sorted((r for r in repos if not r["fork"] and r["name"] != USER),
                    key=lambda r: (-r["stargazers_count"], r["name"]))[:4]

    ASSETS.mkdir(exist_ok=True)
    (ASSETS / "hero.svg").write_text(hero(user), encoding="utf-8")
    (ASSETS / "about.svg").write_text(about_card(user, avatar_uri), encoding="utf-8")
    (ASSETS / "projects.svg").write_text(projects_header(), encoding="utf-8")
    for old in ASSETS.glob("project-*.svg"):
        old.unlink()
    for i, repo in enumerate(picked):
        (ASSETS / f"project-{i}.svg").write_text(project_card(repo), encoding="utf-8")
    (ASSETS / "city.svg").write_text(
        city_card(weeks, total, active, busiest, stamp), encoding="utf-8")

    # keep the README links in sync with whichever repos are on the cards
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    updated = re.sub(r"(<!-- projects:start -->).*?(<!-- projects:end -->)",
                     lambda m: m.group(1) + "\n" + projects_block(picked) + "\n"
                     + m.group(2), text, flags=re.S)
    if updated != text:
        readme.write_text(updated, encoding="utf-8")

    print(f"{total} contributions, {active} active days, busiest {busiest}, "
          f"{len(weeks)} weeks, {len(picked)} projects -> {ASSETS}")


if __name__ == "__main__":
    main()
