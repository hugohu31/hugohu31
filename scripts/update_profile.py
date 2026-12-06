#!/usr/bin/env python3
"""Update the GitHub Profile README with public Codeforces and AtCoder statistics.

The profile is split into two independent platform panels. No contest history is
rendered; the generated content is therefore stable and focused on practice data:

* Codeforces: rating history, problem-solving heatmap, rating histogram, tags.
* AtCoder: rating history, problem-solving heatmap, difficulty histogram, tags.

AtCoder does not publish algorithm tags. This script supports an optional
problem -> tag mapping (``data/atcoder_tags.json`` or ``ATCODER_TAGS_URL``) and
counts every unmapped problem as ``Unclassified`` instead of guessing tags.
"""
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA, ASSETS = ROOT / "data", ROOT / "assets"
CF = os.getenv("CODEFORCES_HANDLE", "Serpent_01")
AC = os.getenv("ATCODER_HANDLE", "Basking")
ATCODER_TAGS_URL = os.getenv("ATCODER_TAGS_URL", "").strip()
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "hugohu31-cp-profile/2.0", "Accept": "application/json"})
TIMEOUT = 40
_last_cf = 0.0

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Palette used by the tag-distribution pie chart and its legend.
PIE_COLORS = [
    "#2563eb",  # blue
    "#f59e0b",  # orange
    "#10b981",  # green
    "#ef4444",  # red
    "#8b5cf6",  # purple
    "#eab308",  # yellow
    "#14b8a6",  # teal
    "#ec4899",  # pink
    "#64748b",  # gray (Other)
]

# Rating boundaries drawn as dashed reference lines.
CF_RATING_THRESHOLDS = [1200, 1400, 1600, 1900, 2100, 2300, 2400, 2600, 3000]
AC_RATING_THRESHOLDS = [400, 800, 1200, 1600, 2000, 2400, 2800, 3200]
RATING_LINE_COLORS = ["#16a34a", "#0d9488", "#2563eb", "#7c3aed", "#db2777", "#f59e0b"]

CF_HEATMAP_COLORS = ["#ebedf0", "#c7dcff", "#8bb8ff", "#3d84f5", "#1249c4"]
AC_HEATMAP_COLORS = ["#ebedf0", "#c3e8da", "#82d2b5", "#2fa87a", "#0f6b4a"]


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
    except (OSError, ValueError):
        return default


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def get_json(url, params=None, retries=4):
    error = None
    for attempt in range(retries):
        try:
            response = SESSION.get(url, params=params, timeout=TIMEOUT)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            error = exc
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 12))
    raise RuntimeError(f"Request failed: {url}: {error}")


def cf_api(method, params):
    global _last_cf
    wait = 2.1 - (time.monotonic() - _last_cf)
    if wait > 0:
        time.sleep(wait)
    payload = get_json("https://codeforces.com/api/" + method, params)
    _last_cf = time.monotonic()
    if not isinstance(payload, dict) or payload.get("status") != "OK":
        raise RuntimeError(f"Codeforces API error ({method}): {payload}")
    return payload["result"]


def fetch_cf():
    print("Fetching Codeforces:", CF)
    info = cf_api("user.info", {"handles": CF})[0]
    rating = cf_api("user.rating", {"handle": CF})
    cached = load(DATA / "codeforces_submissions.json", [])
    known = {x["id"] for x in cached if isinstance(x, dict) and isinstance(x.get("id"), int)}
    fresh, start = [], 1
    while True:
        page = cf_api("user.status", {"handle": CF, "from": start, "count": 1000})
        if not isinstance(page, list):
            raise RuntimeError("Unexpected Codeforces submissions response")
        fresh.extend(x for x in page if isinstance(x, dict))
        # First run scans all pages; subsequent runs stop when old history is reached.
        if len(page) < 1000 or any(x.get("id") in known for x in page):
            break
        start += len(page)
    merged = {x["id"]: x for x in cached + fresh if isinstance(x, dict) and isinstance(x.get("id"), int)}
    submissions = sorted(merged.values(), key=lambda x: x["id"], reverse=True)
    save(DATA / "codeforces_submissions.json", submissions)
    save(DATA / "codeforces_profile.json", info)
    save(DATA / "codeforces_rating.json", rating)
    return info, rating, submissions


def fetch_ac():
    print("Fetching AtCoder:", AC)
    cached = load(DATA / "atcoder_submissions.json", [])
    previous = max((int(x.get("epoch_second", 0)) for x in cached if isinstance(x, dict)), default=0)
    cursor, fresh = max(0, previous - 86400), []
    while True:
        page = get_json(
            "https://kenkoooo.com/atcoder/atcoder-api/v3/user/submissions",
            {"user": AC, "from_second": cursor},
        )
        if not isinstance(page, list):
            raise RuntimeError("Unexpected AtCoder submissions response")
        page = [x for x in page if isinstance(x, dict)]
        fresh.extend(page)
        if len(page) < 500:
            break
        next_cursor = max(int(x.get("epoch_second", cursor)) for x in page) + 1
        if next_cursor <= cursor:
            raise RuntimeError("AtCoder submissions pagination did not advance")
        cursor = next_cursor
        time.sleep(1.1)
    merged = {x["id"]: x for x in cached + fresh if isinstance(x, dict) and isinstance(x.get("id"), int)}
    submissions = sorted(merged.values(), key=lambda x: (x.get("epoch_second", 0), x["id"]))
    history = get_json("https://atcoder.jp/users/" + quote(AC, safe="") + "/history/json")
    models = get_json("https://kenkoooo.com/atcoder/resources/problem-models.json")
    problems = get_json("https://kenkoooo.com/atcoder/resources/problems.json")
    if not isinstance(history, list) or not isinstance(models, dict) or not isinstance(problems, list):
        raise RuntimeError("Unexpected AtCoder rating/difficulty/problem response")
    save(DATA / "atcoder_submissions.json", submissions)
    save(DATA / "atcoder_rating.json", history)
    save(DATA / "atcoder_problem_models.json", models)
    save(DATA / "atcoder_problems.json", problems)
    return history, submissions, models, problems


def load_atcoder_tags():
    """Load an optional AtCoder problem -> tags mapping.

    A committed ``data/atcoder_tags.json`` is used when present. When
    ``ATCODER_TAGS_URL`` is configured, the remote JSON replaces the cache and is
    written back, so every platform keeps its own independent tag statistics.
    """
    cached = load(DATA / "atcoder_tags.json", {})
    if not isinstance(cached, dict):
        cached = {}
    if ATCODER_TAGS_URL:
        try:
            remote = get_json(ATCODER_TAGS_URL)
            if isinstance(remote, dict):
                cached = {str(k): v for k, v in remote.items()}
                save(DATA / "atcoder_tags.json", cached)
                print(f"Updated AtCoder tag mapping ({len(cached):,} problems).")
        except Exception as exc:  # noqa: BLE001 - optional data must never break generation
            print(f"Warning: could not update AtCoder tag mapping: {exc}", file=sys.stderr)
    mapping = {}
    for key, value in cached.items():
        mapping[str(key).strip().lower()] = ac_tag_list(value)
    return mapping


def ac_tag_list(value):
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        return [x for x in value.replace(",", " ").split() if x]
    return []


def cf_key(p):
    if p.get("contestId") is not None and p.get("index"):
        return f'{p["contestId"]}-{p["index"]}'
    return f'{p.get("problemsetName", "unknown")}-{p.get("index", "unknown")}'


def cf_url(p):
    if p.get("contestId") is not None and p.get("index"):
        return f'https://codeforces.com/contest/{p["contestId"]}/problem/{p["index"]}'
    return "https://codeforces.com/problemset"


def ac_url(pid):
    return f"https://atcoder.jp/contests/{pid.split('_', 1)[0]}/tasks/{pid}"


def ac_rating_point(item):
    try:
        date = datetime.fromisoformat(str(item["EndTime"]).replace("Z", "+00:00"))
        return int(date.timestamp()), int(item["NewRating"])
    except (KeyError, TypeError, ValueError):
        return None


def esc(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def md(value):
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")


def shorten(value, limit):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def icon_star(cx, cy, color):
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        radius = 8.0 if i % 2 == 0 else 3.6
        points.append(f"{cx + radius * math.cos(angle):.1f},{cy + radius * math.sin(angle):.1f}")
    point_text = " ".join(points)
    return f'<polygon points="{point_text}" fill="{color}"/>'


def icon_medal(cx, cy, color):
    return (
        f'<path d="M{cx - 4} {cy + 4} L{cx - 8} {cy + 13} L{cx} {cy + 10} '
        f'L{cx + 8} {cy + 13} L{cx + 4} {cy + 4} Z" fill="{color}"/>'
        f'<circle cx="{cx}" cy="{cy - 2}" r="7" fill="{color}"/>'
        f'<circle cx="{cx}" cy="{cy - 2}" r="3" fill="#fff"/>'
    )


def icon_bolt(cx, cy, color):
    return (
        f'<polygon points="{cx + 1},{cy - 11} {cx - 7},{cy + 1} {cx - 1},{cy + 1} '
        f'{cx - 3},{cy + 11} {cx + 7},{cy - 2} {cx + 1},{cy - 2}" fill="{color}"/>'
    )


def icon_trophy(cx, cy, color):
    return (
        f'<path d="M{cx - 11} {cy - 10} H{cx + 11} V{cy - 3} '
        f'A11 11 0 0 1 {cx - 11} {cy - 3} Z" fill="{color}"/>'
        f'<path d="M{cx - 11} {cy - 7} C{cx - 19} {cy - 7} {cx - 19} {cy - 1} '
        f'{cx - 11} {cy - 1}" fill="none" stroke="{color}" stroke-width="2"/>'
        f'<path d="M{cx + 11} {cy - 7} C{cx + 19} {cy - 7} {cx + 19} {cy - 1} '
        f'{cx + 11} {cy - 1}" fill="none" stroke="{color}" stroke-width="2"/>'
        f'<rect x="{cx - 2}" y="{cy + 7}" width="4" height="5" fill="{color}"/>'
        f'<rect x="{cx - 8}" y="{cy + 12}" width="16" height="3" rx="1.5" fill="{color}"/>'
    )


def icon_arrow(cx, cy, color, up=True):
    if up:
        points = (
            f"{cx},{cy - 12} {cx - 10},{cy} {cx - 4},{cy} {cx - 4},{cy + 12} "
            f"{cx + 4},{cy + 12} {cx + 4},{cy} {cx + 10},{cy}"
        )
    else:
        points = (
            f"{cx},{cy + 12} {cx - 10},{cy} {cx - 4},{cy} {cx - 4},{cy - 12} "
            f"{cx + 4},{cy - 12} {cx + 4},{cy} {cx + 10},{cy}"
        )
    return f'<polygon points="{points}" fill="{color}"/>'


def icon_calendar(cx, cy, color):
    return (
        f'<rect x="{cx - 11}" y="{cy - 9}" width="22" height="20" rx="3" '
        f'fill="none" stroke="{color}" stroke-width="2"/>'
        f'<line x1="{cx - 11}" y1="{cy - 3}" x2="{cx + 11}" y2="{cy - 3}" '
        f'stroke="{color}" stroke-width="2"/>'
        f'<line x1="{cx - 6}" y1="{cy - 13}" x2="{cx - 6}" y2="{cy - 7}" '
        f'stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        f'<line x1="{cx + 6}" y1="{cy - 13}" x2="{cx + 6}" y2="{cy - 7}" '
        f'stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    )


def stat_line(y, icon, label, value, color):
    return (
        icon
        + f'<text x="210" y="{y}" font-family="Arial,sans-serif" font-size="15" fill="#6b7280">'
        f'{esc(label)}: <tspan font-weight="700" fill="{color}">{esc(value)}</tspan></text>'
    )


def write_profile_svg(platform, handle, badge, current, peak, rank_label, rank_value,
                      color, filename):
    w, h = 900, 190
    initial = (handle[:1] or "?").upper()
    badge_w = max(54.0, len(badge) * 7.5 + 20)
    badge_x = min(180 + len(handle) * 15.5 + 14, w - 24 - badge_w)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(platform)} profile">'
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="#fff" stroke="#e5e7eb"/>'
        f'<text x="{w - 24}" y="36" text-anchor="end" font-family="Arial,sans-serif" '
        f'font-size="11" letter-spacing="1.5" fill="#9ca3af">{esc(platform.upper())}</text>'
        f'<circle cx="100" cy="95" r="60" fill="none" stroke="{color}" '
        f'stroke-opacity="0.15" stroke-width="8"/>'
        f'<circle cx="100" cy="95" r="50" fill="{color}" fill-opacity="0.12" '
        f'stroke="{color}" stroke-width="3"/>'
        f'<text x="100" y="109" text-anchor="middle" font-family="Arial,sans-serif" '
        f'font-size="38" font-weight="700" fill="{color}">{esc(initial)}</text>'
        f'<text x="180" y="66" font-family="Arial,sans-serif" font-size="28" '
        f'font-weight="700" fill="#111827">{esc(handle)}</text>'
        f'<rect x="{badge_x:.1f}" y="44" width="{badge_w:.1f}" height="26" rx="13" fill="{color}"/>'
        f'<text x="{badge_x + badge_w / 2:.1f}" y="61" text-anchor="middle" '
        f'font-family="Arial,sans-serif" font-size="12" font-weight="700" fill="#fff">'
        f'{esc(badge)}</text>'
        + stat_line(110, icon_star(190, 105, "#f59e0b"), "Current Rating", current, color)
        + stat_line(140, icon_medal(190, 135, "#ec4899"), "Max Rating", peak, color)
        + stat_line(170, icon_bolt(190, 165, "#10b981"), rank_label, rank_value, color)
        + "</svg>"
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def write_contest_stats_svg(title, cards, filename):
    w, h = 900, 334
    card_w, card_h = 272, 120
    left, top, gap_x, gap_y = 24, 58, 18, 18
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(title)}">',
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="#fff" stroke="#e5e7eb"/>',
        f'<text x="28" y="38" font-family="Arial,sans-serif" font-size="20" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>',
    ]
    for index, (icon_name, icon_color, value, label) in enumerate(cards):
        column, row = index % 3, index // 3
        x = left + column * (card_w + gap_x)
        y = top + row * (card_h + gap_y)
        cx, cy = x + card_w / 2, y + 30
        if icon_name == "trophy":
            icon = icon_trophy(cx, cy, icon_color)
        elif icon_name == "up":
            icon = icon_arrow(cx, cy, icon_color, up=True)
        elif icon_name == "down":
            icon = icon_arrow(cx, cy, icon_color, up=False)
        else:
            icon = icon_calendar(cx, cy, icon_color)
        parts.append(
            f'<rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="10" '
            f'fill="#f8fafc" stroke="#e5e7eb"/>'
        )
        parts.append(icon)
        parts.append(
            f'<text x="{cx:.1f}" y="{y + 78}" text-anchor="middle" '
            f'font-family="Arial,sans-serif" font-size="22" font-weight="700" '
            f'fill="#111827">{esc(value)}</text>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{y + 102}" text-anchor="middle" '
            f'font-family="Arial,sans-serif" font-size="12" fill="#6b7280">'
            f'{esc(label)}</text>'
        )
    parts.append("</svg>")
    (ASSETS / filename).write_text("".join(parts), encoding="utf-8")


def write_rating_svg(title, points, filename, color, thresholds):
    w, h = 900, 360
    left, right, top, bottom = 76, 30, 72, 58
    plot_w, plot_h = w - left - right, h - top - bottom
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(title)}">',
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="#fff" stroke="#e5e7eb"/>',
        f'<text x="28" y="38" font-family="Arial,sans-serif" font-size="20" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>',
    ]
    if not points:
        parts.append(
            f'<text x="{w / 2:.1f}" y="{top + plot_h / 2:.1f}" text-anchor="middle" '
            f'font-size="13" fill="#9ca3af">No rated contests yet</text></svg>'
        )
        (ASSETS / filename).write_text("".join(parts), encoding="utf-8")
        return

    values = [point[1] for point in points]
    low = max(0, min(values) - 100)
    high = max(values) + 100
    if high <= low:
        high = low + 1
    plotted = points[-120:]

    visible = [threshold for threshold in thresholds if low <= threshold <= high]
    if len(visible) > 5:
        indices = sorted({round(i * (len(visible) - 1) / 4) for i in range(5)})
        visible = [visible[index] for index in indices]
    if not visible:
        span = high - low
        visible = sorted({int(low + span * i / 4) for i in range(1, 4)})

    def x_of(index):
        return left + index * plot_w / max(1, len(plotted) - 1)

    def y_of(value):
        return top + (high - value) * plot_h / (high - low)

    parts.append(
        f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" rx="8" '
        f'fill="none" stroke="#eef1f5"/>'
    )

    count = len(plotted)
    if count > 1:
        step = max(1, count // 4)
        label_indices = list(range(0, count - 1, step))
        if label_indices and count - 1 - label_indices[-1] < step:
            label_indices[-1] = count - 1
        elif label_indices and label_indices[-1] != count - 1:
            label_indices.append(count - 1)
    else:
        label_indices = [0]

    for index in label_indices:
        x = x_of(index)
        parts.append(
            f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + plot_h}" '
            f'stroke="#eef1f5" stroke-dasharray="3 4"/>'
        )

    for index, threshold in enumerate(visible):
        line_color = RATING_LINE_COLORS[index % len(RATING_LINE_COLORS)]
        y = y_of(threshold)
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            f'stroke="{line_color}" stroke-width="1.2" stroke-dasharray="4 4"/>'
            f'<text x="{left - 12}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="{line_color}">{threshold}</text>'
        )

    coords = [(x_of(index), y_of(value)) for index, (_, value) in enumerate(plotted)]
    if len(coords) == 1:
        path = f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"
    else:
        path_parts = [f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"]
        for index in range(len(coords) - 1):
            p0 = coords[index - 1] if index > 0 else coords[index]
            p1 = coords[index]
            p2 = coords[index + 1]
            p3 = coords[index + 2] if index + 2 < len(coords) else p2
            cp1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            cp2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            path_parts.append(
                f"C {cp1[0]:.1f} {cp1[1]:.1f} {cp2[0]:.1f} {cp2[1]:.1f} "
                f"{p2[0]:.1f} {p2[1]:.1f}"
            )
        path = " ".join(path_parts)

    def band_color(value):
        band = 0
        for index, threshold in enumerate(visible):
            if value >= threshold:
                band = index + 1
        return RATING_LINE_COLORS[min(band, len(RATING_LINE_COLORS) - 1)]

    parts.append(
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="3" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
    )
    for index, (x, y) in enumerate(coords):
        radius = 5.0 if index == len(coords) - 1 else 3.5
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" '
            f'fill="{band_color(plotted[index][1])}" stroke="#fff" stroke-width="1.5"/>'
        )

    parts.append(
        f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" '
        f'y2="{top + plot_h}" stroke="#d1d5db"/>'
    )
    for index in label_indices:
        x = x_of(index)
        parts.append(
            f'<line x1="{x:.1f}" y1="{top + plot_h}" x2="{x:.1f}" y2="{top + plot_h + 5}" '
            f'stroke="#d1d5db"/>'
            f'<text x="{x:.1f}" y="{h - 28}" text-anchor="middle" font-size="11" '
            f'fill="#6b7280">Contest {index + 1}</text>'
        )
    parts.append("</svg>")
    (ASSETS / filename).write_text("".join(parts), encoding="utf-8")


def write_heatmap_svg(title, activity, filename, colors, weeks=53):
    """GitHub-style calendar heatmap for one platform.

    ``activity`` is a list of ``(timestamp, problem name)`` pairs. Each problem
    contributes to the UTC date on which it was first accepted.
    """
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=end.weekday()) - timedelta(weeks=weeks - 1)
    counts = Counter()
    names = defaultdict(list)
    for ts, name in activity:
        try:
            day = datetime.fromtimestamp(int(ts), timezone.utc).date()
        except (TypeError, ValueError, OSError, OverflowError):
            continue
        if start <= day <= end:
            counts[day] += 1
            names[day].append(str(name))

    left, top, cell, pitch = 42, 66, 14, 16
    width = 900
    grid_bottom = top + 7 * pitch
    height = grid_bottom + 46
    total = sum(counts.values())

    def level(value):
        if value <= 0:
            return colors[0]
        if value == 1:
            return colors[1]
        if value == 2:
            return colors[2]
        if value <= 4:
            return colors[3]
        return colors[4]

    cells = []
    for week in range(weeks):
        for weekday in range(7):
            day = start + timedelta(weeks=week, days=weekday)
            if day > end:
                continue
            value = counts.get(day, 0)
            tip = f"{day.isoformat()} · {value} problem{'s' if value != 1 else ''}"
            if value:
                listed = names[day][:8]
                tip += ": " + ", ".join(listed)
                if len(names[day]) > len(listed):
                    tip += f" (+{len(names[day]) - len(listed)} more)"
            else:
                tip += " solved"
            cells.append(
                f'<rect x="{left + week * pitch}" y="{top + weekday * pitch}" '
                f'width="{cell}" height="{cell}" rx="3" fill="{level(value)}">'
                f"<title>{esc(tip)}</title></rect>"
            )

    month_labels = []
    last_x = -999
    for week in range(weeks):
        monday = start + timedelta(weeks=week)
        marker = start if week == 0 else None
        if marker is None:
            for offset in range(7):
                day = monday + timedelta(days=offset)
                if day > end:
                    break
                if day.day == 1:
                    marker = day
                    break
        if marker is None:
            continue
        x = left + week * pitch
        if x - last_x < 30:
            continue
        month_labels.append(
            f'<text x="{x}" y="{top - 9}" font-size="11" fill="#6b7280">'
            f'{MONTHS[marker.month - 1]}</text>'
        )
        last_x = x

    weekday_labels = "".join(
        f'<text x="{left - 8}" y="{top + row * pitch + 11}" text-anchor="end" '
        f'font-size="10" fill="#6b7280">{label}</text>'
        for row, label in ((0, "Mon"), (2, "Wed"), (4, "Fri"))
    )

    legend_y = grid_bottom + 20
    legend = [
        f'<text x="{left}" y="{legend_y + 12}" font-size="10" fill="#6b7280">Less</text>'
    ]
    for i, color in enumerate(colors):
        legend.append(
            f'<rect x="{left + 34 + i * 18}" y="{legend_y}" width="14" height="14" '
            f'rx="3" fill="{color}"/>'
        )
    legend.append(
        f'<text x="{left + 34 + 5 * 18 + 4}" y="{legend_y + 12}" '
        f'font-size="10" fill="#6b7280">More</text>'
    )

    subtitle = (
        f"{start.isoformat()} – {end.isoformat()} · "
        f"{total:,} problems first solved in this period"
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">'
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" '
        f'fill="#fff" stroke="#e5e7eb"/>'
        f'<text x="{left}" y="29" font-family="Arial,sans-serif" font-size="19" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>'
        f'<text x="{left}" y="46" font-family="Arial,sans-serif" font-size="11" '
        f'fill="#6b7280">{esc(subtitle)}</text>'
        + "".join(month_labels) + weekday_labels + "".join(cells) + "".join(legend) +
        "</svg>"
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def rounded_top_bar(x, y, width, height, radius, color, tip):
    radius = min(radius, width / 2, height)
    path = (
        f"M{x:.1f} {y + height:.1f} L{x:.1f} {y + radius:.1f} "
        f"Q{x:.1f} {y:.1f} {x + radius:.1f} {y:.1f} "
        f"L{x + width - radius:.1f} {y:.1f} "
        f"Q{x + width:.1f} {y:.1f} {x + width:.1f} {y + radius:.1f} "
        f"L{x + width:.1f} {y + height:.1f} Z"
    )
    return f'<path d="{path}" fill="{color}"><title>{esc(tip)}</title></path>'


def write_histogram_svg(title, entries, filename, color, x_label):
    """Vertical histogram with rotated bucket labels and an axis title."""
    width, height = 900, 400
    left, right, top, bottom = 64, 28, 84, 84
    plot_w, plot_h = width - left - right, height - top - bottom
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">',
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" '
        f'fill="#fff" stroke="#e5e7eb"/>',
        f'<text x="28" y="38" font-family="Arial,sans-serif" font-size="20" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>',
    ]
    if not entries:
        parts.append(
            f'<text x="{width / 2:.1f}" y="{top + plot_h / 2:.1f}" text-anchor="middle" '
            f'font-size="13" fill="#9ca3af">No solved problems yet</text></svg>'
        )
        (ASSETS / filename).write_text("".join(parts), encoding="utf-8")
        return

    maximum = max(count for _, count, _ in entries)
    if maximum <= 4:
        axis_max, divisions = 4, 4
    else:
        raw = maximum / 4
        if raw >= 5:
            step = max(1, math.ceil(raw / 5) * 5)
        else:
            step = max(1, math.ceil(raw))
        axis_max, divisions = step * 4, 4

    for index in range(divisions + 1):
        value = axis_max * index / divisions
        y = top + plot_h - plot_h * index / divisions
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            f'stroke="#e5e7eb" stroke-dasharray="3 4"/>'
            f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#6b7280">{value:g}</text>'
        )

    slot = plot_w / len(entries)
    bar_w = min(30.0, slot * 0.6)
    for index, (label, count, full_label) in enumerate(entries):
        center = left + slot * (index + 0.5)
        if count:
            bar_h = plot_h * count / axis_max
            y = top + plot_h - bar_h
            parts.append(
                rounded_top_bar(
                    center - bar_w / 2, y, bar_w, bar_h, 4, color,
                    f"{full_label}: {count:,} problems",
                )
            )
            parts.append(
                f'<text x="{center:.1f}" y="{y - 6:.1f}" text-anchor="middle" '
                f'font-size="11" fill="#374151">{count:,}</text>'
            )
        tx, ty = center, top + plot_h + 18
        parts.append(
            f'<text x="{tx:.1f}" y="{ty:.1f}" transform="rotate(-45 {tx:.1f} {ty:.1f})" '
            f'text-anchor="end" font-size="10" fill="#6b7280">{esc(label)}</text>'
        )

    parts.append(
        f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" '
        f'y2="{top + plot_h}" stroke="#d1d5db"/>'
        f'<text x="{left + plot_w / 2:.1f}" y="{height - 14}" text-anchor="middle" '
        f'font-size="12" fill="#6b7280">{esc(x_label)}</text>'
        f'<text x="20" y="{top + plot_h / 2:.1f}" '
        f'transform="rotate(-90 20 {top + plot_h / 2:.1f})" text-anchor="middle" '
        f'font-size="12" fill="#6b7280">Solved</text>'
    )
    parts.append("</svg>")
    (ASSETS / filename).write_text("".join(parts), encoding="utf-8")


def write_pie_svg(title, items, filename):
    """Pie chart for the top tags, with a five-column legend below."""
    width, height = 900, 400
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">',
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" '
        f'fill="#fff" stroke="#e5e7eb"/>',
        f'<text x="28" y="38" font-family="Arial,sans-serif" font-size="20" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>',
    ]
    total = sum(count for _, count in items)
    if not items or total <= 0:
        parts.append(
            f'<circle cx="{width / 2:.1f}" cy="185" r="85" fill="#f1f5f9"/>'
            f'<text x="{width / 2:.1f}" y="190" text-anchor="middle" '
            f'font-size="13" fill="#9ca3af">No tag data</text></svg>'
        )
        (ASSETS / filename).write_text("".join(parts), encoding="utf-8")
        return

    cx, cy, radius = 450, 190, 100
    start = -90.0
    for index, (label, count) in enumerate(items):
        color = PIE_COLORS[index % len(PIE_COLORS)]
        angle = 360.0 * count / total
        percent = 100.0 * count / total
        if len(items) == 1:
            parts.append(
                f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{color}">'
                f'<title>{esc(label)}: {count:,} (100%)</title></circle>'
            )
        else:
            a1 = math.radians(start)
            a2 = math.radians(start + angle)
            x1 = cx + radius * math.cos(a1)
            y1 = cy + radius * math.sin(a1)
            x2 = cx + radius * math.cos(a2)
            y2 = cy + radius * math.sin(a2)
            large = 1 if angle > 180 else 0
            path = (
                f"M {cx} {cy} L {x1:.1f} {y1:.1f} "
                f"A {radius} {radius} 0 {large} 1 {x2:.1f} {y2:.1f} Z"
            )
            parts.append(
                f'<path d="{path}" fill="{color}" stroke="#fff" stroke-width="2">'
                f'<title>{esc(label)}: {count:,} ({percent:.0f}%)</title></path>'
            )
            if percent >= 2.5:
                mid = math.radians(start + angle / 2)
                lx = cx + (radius + 22) * math.cos(mid)
                ly = cy + (radius + 22) * math.sin(mid)
                if math.cos(mid) > 0.2:
                    anchor = "start"
                elif math.cos(mid) < -0.2:
                    anchor = "end"
                else:
                    anchor = "middle"
                parts.append(
                    f'<text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="{anchor}" '
                    f'font-size="11" font-weight="700" fill="#374151">{percent:.0f}%</text>'
                )
        start += angle

    columns = 5
    cell_w = (width - 56) / columns
    legend_y = cy + radius + 45
    for index, (label, _) in enumerate(items):
        column, row = index % columns, index // columns
        x = 28 + column * cell_w
        y = legend_y + row * 25
        color = PIE_COLORS[index % len(PIE_COLORS)]
        parts.append(
            f'<circle cx="{x + 5:.1f}" cy="{y - 4}" r="5" fill="{color}"/>'
            f'<text x="{x + 16:.1f}" y="{y}" font-family="Arial,sans-serif" '
            f'font-size="11" fill="#374151">{esc(label)}</text>'
        )
    parts.append("</svg>")
    (ASSETS / filename).write_text("".join(parts), encoding="utf-8")


def build_cf_solved(submissions):
    """Return ``key -> {problem, first, last, submission}`` for unique ACs."""
    solved = {}
    for sub in submissions:
        if sub.get("verdict") != "OK":
            continue
        problem = sub.get("problem")
        if not isinstance(problem, dict):
            continue
        key = cf_key(problem)
        try:
            ts = int(sub.get("creationTimeSeconds", 0))
        except (TypeError, ValueError):
            ts = 0
        record = solved.get(key)
        if record is None:
            solved[key] = {"problem": problem, "first": ts, "last": ts, "submission": sub}
        else:
            record["first"] = min(record["first"], ts)
            if ts >= record["last"]:
                record["last"] = ts
                record["submission"] = sub
    return solved


def build_ac_solved(submissions):
    """Return ``problem_id -> {first, last, submission}`` for unique ACs."""
    solved = {}
    for sub in submissions:
        if sub.get("result") != "AC":
            continue
        pid = str(sub.get("problem_id") or "")
        if not pid:
            continue
        try:
            ts = int(sub.get("epoch_second", 0))
        except (TypeError, ValueError):
            ts = 0
        record = solved.get(pid)
        if record is None:
            solved[pid] = {"first": ts, "last": ts, "submission": sub}
        else:
            record["first"] = min(record["first"], ts)
            if ts >= record["last"]:
                record["last"] = ts
                record["submission"] = sub
    return solved


def tag_distribution(tag_lists, top_n=8):
    """Count tags once per problem and group everything after the top N as Other."""
    counts = Counter()
    for tags in tag_lists:
        counts.update({str(tag).strip() for tag in tags if str(tag).strip()})
    total = sum(counts.values())
    # Stable tie-break by tag name keeps SVG output deterministic across runs.
    top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:top_n]
    other = total - sum(count for _, count in top)
    items = [(name, count) for name, count in top]
    if other:
        items.append(("Other", other))
    return items, total


def histogram_entries(counter, step, start_min):
    """Build ordered histogram buckets between the lowest and highest used bucket."""
    used = [bucket for bucket, count in counter.items() if count > 0]
    if used:
        start = max(start_min, min(used))
        end = max(used)
    else:
        start = end = start_min
    return [
        (str(bucket), counter.get(bucket, 0), f"{bucket}–{bucket + step - 1}")
        for bucket in range(start, end + step, step)
    ]


def atcoder_rating_name(value):
    if not isinstance(value, (int, float)):
        return "Unrated"
    if value < 400:
        return "Gray"
    if value < 800:
        return "Brown"
    if value < 1200:
        return "Green"
    if value < 1600:
        return "Cyan"
    if value < 2000:
        return "Blue"
    if value < 2400:
        return "Yellow"
    if value < 2800:
        return "Orange"
    if value < 3200:
        return "Red"
    return "Gold"


def generate(cf, ac):
    info, cf_history, cf_subs = cf
    ac_history, ac_subs, models, ac_problems = ac

    ac_titles = {}
    for problem in ac_problems:
        if isinstance(problem, dict) and problem.get("id"):
            pid = str(problem["id"])
            ac_titles[pid] = str(problem.get("title") or pid)

    cf_solved = build_cf_solved(cf_subs)
    ac_solved = build_ac_solved(ac_subs)

    cf_activity = [
        (record["first"], str(record["problem"].get("name") or key))
        for key, record in cf_solved.items()
    ]
    ac_activity = [
        (record["first"], ac_titles.get(pid, pid))
        for pid, record in ac_solved.items()
    ]

    cf_hist = Counter()
    cf_unrated = 0
    for record in cf_solved.values():
        rating_value = record["problem"].get("rating")
        if isinstance(rating_value, (int, float)):
            bucket = min(3600, max(800, int(rating_value))) // 100 * 100
            cf_hist[bucket] += 1
        else:
            cf_unrated += 1
    cf_entries = histogram_entries(cf_hist, 100, 800)

    ac_hist = Counter()
    ac_unrated = 0
    for pid in ac_solved:
        model = models.get(pid, {}) if isinstance(models, dict) else {}
        difficulty = model.get("difficulty") if isinstance(model, dict) else None
        if isinstance(difficulty, (int, float)):
            bucket = min(3600, max(0, int(difficulty))) // 200 * 200
            ac_hist[bucket] += 1
        else:
            ac_unrated += 1
    ac_entries = histogram_entries(ac_hist, 200, 0)

    cf_tag_items, cf_tag_total = tag_distribution(
        [record["problem"].get("tags", []) for record in cf_solved.values()]
    )
    ac_tag_map = load_atcoder_tags()
    ac_tag_items, ac_tag_total = tag_distribution(
        [ac_tag_map.get(pid.lower(), []) for pid in ac_solved]
    )

    cf_points = []
    for item in cf_history:
        if not isinstance(item, dict):
            continue
        try:
            cf_points.append((int(item["ratingUpdateTimeSeconds"]), int(item["newRating"])))
        except (KeyError, TypeError, ValueError):
            continue
    ac_points = [
        point for item in ac_history
        if isinstance(item, dict) and (point := ac_rating_point(item)) is not None
    ]

    cf_ranks, cf_contest_times = [], []
    for item in cf_history:
        if not isinstance(item, dict):
            continue
        try:
            cf_contest_times.append(int(item["ratingUpdateTimeSeconds"]))
        except (KeyError, TypeError, ValueError):
            pass
        try:
            cf_ranks.append(int(item["rank"]))
        except (KeyError, TypeError, ValueError):
            pass
    cf_best_rank = min(cf_ranks) if cf_ranks else None
    cf_worst_rank = max(cf_ranks) if cf_ranks else None
    cf_first_date = (
        datetime.fromtimestamp(min(cf_contest_times), timezone.utc).strftime("%Y-%m-%d")
        if cf_contest_times else "—"
    )
    cf_last_date = (
        datetime.fromtimestamp(max(cf_contest_times), timezone.utc).strftime("%Y-%m-%d")
        if cf_contest_times else "—"
    )
    cf_contests = len(cf_history)

    ac_places, ac_contest_times = [], []
    for item in ac_history:
        if not isinstance(item, dict):
            continue
        point = ac_rating_point(item)
        if point:
            ac_contest_times.append(point[0])
        try:
            ac_places.append(int(item["Place"]))
        except (KeyError, TypeError, ValueError):
            pass
    ac_best_rank = min(ac_places) if ac_places else None
    ac_worst_rank = max(ac_places) if ac_places else None
    ac_first_date = (
        datetime.fromtimestamp(min(ac_contest_times), timezone.utc).strftime("%Y-%m-%d")
        if ac_contest_times else "—"
    )
    ac_last_date = (
        datetime.fromtimestamp(max(ac_contest_times), timezone.utc).strftime("%Y-%m-%d")
        if ac_contest_times else "—"
    )
    ac_contests = len(ac_history)

    cf_current, cf_peak = info.get("rating"), info.get("maxRating")
    ac_current = ac_points[-1][1] if ac_points else None
    ac_peak = max((point[1] for point in ac_points), default=None)
    cf_badge = str(info.get("rank") or "Unrated").title()
    cf_rank_value = str(info.get("maxRank") or "—")
    ac_badge = atcoder_rating_name(ac_current)
    ac_rank_value = str(ac_best_rank) if ac_best_rank is not None else "—"
    now = datetime.now(timezone.utc)
    updated = now.strftime("%Y-%m-%d %H:%M UTC")
    asset_version = now.strftime("%Y%m%d%H%M")

    def asset(name):
        # Bust GitHub's image proxy cache when the committed SVG changes.
        return f"assets/{name}?v={asset_version}"

    def rating(value):
        return str(int(value)) if isinstance(value, (int, float)) else "Unrated"

    def number(value):
        return f"{int(value):,}" if isinstance(value, (int, float)) else "—"

    def rank_text(value):
        return str(value) if value is not None else "—"

    recent = []
    for key, record in cf_solved.items():
        problem = record["problem"]
        rating_value = problem.get("rating")
        recent.append((
            record["last"], "Codeforces", str(problem.get("name") or key), cf_url(problem),
            str(int(rating_value)) if isinstance(rating_value, (int, float)) else "Unrated",
        ))
    for pid, record in ac_solved.items():
        model = models.get(pid, {}) if isinstance(models, dict) else {}
        difficulty = model.get("difficulty") if isinstance(model, dict) else None
        recent.append((
            record["last"], "AtCoder", ac_titles.get(pid, pid), ac_url(pid),
            str(max(0, round(difficulty))) if isinstance(difficulty, (int, float)) else "Unrated",
        ))
    recent.sort(key=lambda item: item[0], reverse=True)
    recent = recent[:10]

    lines = [
        f"**Last updated:** {updated}",
        "",
        "## Overall Statistics",
        "",
        "| Total solved | Codeforces | AtCoder |",
        "| ---: | ---: | ---: |",
        f"| **{number(len(cf_solved) + len(ac_solved))}** | "
        f"{number(len(cf_solved))} | {number(len(ac_solved))} |",
        "",
        "<sub>Each platform is de-duplicated separately. A problem solved on both "
        "platforms is counted once on each platform.</sub>",
        "",
        "## Codeforces",
        "",
        f"**Handle:** [`{CF}`](https://codeforces.com/profile/{CF})",
        "",
        f"![Codeforces profile]({asset('codeforces-profile.svg')})",
        "",
        f"![Codeforces contest stats]({asset('codeforces-contests.svg')})",
        "",
        f"![Codeforces rating changes]({asset('codeforces-rating.svg')})",
        "",
        f"![Codeforces problems solved by rating]({asset('codeforces-difficulty.svg')})",
        "",
        f"![Codeforces tags distribution]({asset('codeforces-tags.svg')})",
        "",
        f"![Codeforces problem solving heatmap]({asset('codeforces-heatmap.svg')})",
        "",
        "## AtCoder",
        "",
        f"**Handle:** [`{AC}`](https://atcoder.jp/users/{AC})",
        "",
        f"![AtCoder profile]({asset('atcoder-profile.svg')})",
        "",
        f"![AtCoder contest stats]({asset('atcoder-contests.svg')})",
        "",
        f"![AtCoder rating changes]({asset('atcoder-rating.svg')})",
        "",
        f"![AtCoder problems solved by difficulty]({asset('atcoder-difficulty.svg')})",
        "",
        f"![AtCoder tags distribution]({asset('atcoder-tags.svg')})",
        "",
        f"![AtCoder problem solving heatmap]({asset('atcoder-heatmap.svg')})",
        "",
        "## Recent Solved Problems",
        "",
        "| Platform | Problem | Difficulty |",
        "| --- | --- | ---: |",
    ]
    if recent:
        for _, platform, name, url, difficulty in recent:
            lines.append(f"| {platform} | [{md(shorten(name, 80))}]({url}) | {difficulty} |")
    else:
        lines.append("| — | No accepted submissions yet | — |")
    lines += [
        "",
        f"<sub>Rating histograms count rated problems only: {cf_unrated:,} Codeforces "
        f"and {ac_unrated:,} AtCoder solved problems have no rating or difficulty "
        "estimate and are excluded. Tags Distribution groups the top 8 tags and puts "
        "the rest into Other; a problem may contribute to more than one tag. AtCoder "
        "tags come from the optional mapping; untagged problems do not contribute to "
        "the pie. Heatmaps cover the last 52 weeks in UTC.</sub>",
    ]

    write_profile_svg(
        "Codeforces", CF, cf_badge, rating(cf_current), rating(cf_peak),
        "Max Rank", cf_rank_value, "#2563eb", "codeforces-profile.svg",
    )
    write_contest_stats_svg(
        "Contest Stats",
        [
            ("trophy", "#f59e0b", number(cf_contests), "Contests"),
            ("up", "#10b981", rank_text(cf_best_rank), "Best Rank"),
            ("down", "#ef4444", rank_text(cf_worst_rank), "Worst Rank"),
            ("calendar", "#8b5cf6", cf_first_date, "First Contest"),
            ("calendar", "#ec4899", cf_last_date, "Last Contest"),
            ("trophy", "#10b981", number(len(cf_solved)), "Total Solved"),
        ],
        "codeforces-contests.svg",
    )
    write_rating_svg(
        "Rating Changes Over Time", cf_points, "codeforces-rating.svg",
        "#2563eb", CF_RATING_THRESHOLDS,
    )
    write_heatmap_svg(
        "Codeforces · Problem Solving Heatmap", cf_activity,
        "codeforces-heatmap.svg", CF_HEATMAP_COLORS,
    )
    write_histogram_svg(
        "Problems Solved by Rating", cf_entries, "codeforces-difficulty.svg",
        "#2563eb", "Problem Rating",
    )
    write_pie_svg("Tags Distribution", cf_tag_items, "codeforces-tags.svg")

    write_profile_svg(
        "AtCoder", AC, ac_badge, rating(ac_current), rating(ac_peak),
        "Best Rank", ac_rank_value, "#10b981", "atcoder-profile.svg",
    )
    write_contest_stats_svg(
        "Contest Stats",
        [
            ("trophy", "#f59e0b", number(ac_contests), "Contests"),
            ("up", "#10b981", rank_text(ac_best_rank), "Best Rank"),
            ("down", "#ef4444", rank_text(ac_worst_rank), "Worst Rank"),
            ("calendar", "#8b5cf6", ac_first_date, "First Contest"),
            ("calendar", "#ec4899", ac_last_date, "Last Contest"),
            ("trophy", "#10b981", number(len(ac_solved)), "Total Solved"),
        ],
        "atcoder-contests.svg",
    )
    write_rating_svg(
        "Rating Changes Over Time", ac_points, "atcoder-rating.svg",
        "#10b981", AC_RATING_THRESHOLDS,
    )
    write_heatmap_svg(
        "AtCoder · Problem Solving Heatmap", ac_activity,
        "atcoder-heatmap.svg", AC_HEATMAP_COLORS,
    )
    write_histogram_svg(
        "Problems Solved by Difficulty", ac_entries, "atcoder-difficulty.svg",
        "#10b981", "Estimated Difficulty",
    )
    write_pie_svg("Tags Distribution", ac_tag_items, "atcoder-tags.svg")

    return "\n".join(lines), {
        "generated_at_utc": updated,
        "codeforces_solved": len(cf_solved),
        "atcoder_solved": len(ac_solved),
        "total_solved": len(cf_solved) + len(ac_solved),
        "codeforces_contests": cf_contests,
        "atcoder_contests": ac_contests,
        "codeforces_rating": cf_current,
        "codeforces_peak_rating": cf_peak,
        "atcoder_rating": ac_current,
        "atcoder_peak_rating": ac_peak,
        "codeforces_tag_occurrences": cf_tag_total,
        "atcoder_tag_occurrences": ac_tag_total,
    }


def update_readme(section):
    path = ROOT / "README.md"
    content = path.read_text(encoding="utf-8")
    start, end = "<!-- CP-STATS:START -->", "<!-- CP-STATS:END -->"
    if start not in content or end not in content:
        raise RuntimeError("README.md is missing CP-STATS markers")
    before, rest = content.split(start, 1)
    _, after = rest.split(end, 1)
    path.write_text(before + start + "\n" + section + "\n" + end + after, encoding="utf-8")


def main():
    DATA.mkdir(exist_ok=True)
    ASSETS.mkdir(exist_ok=True)
    try:
        cf = fetch_cf()
        ac = fetch_ac()
        section, summary = generate(cf, ac)
        update_readme(section)
        save(DATA / "summary.json", summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        print("README and SVG charts updated.")
        return 0
    except Exception as exc:  # noqa: BLE001 - keep the profile untouched on failure
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Update aborted; the README statistics section was not replaced.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
