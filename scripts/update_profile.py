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

# Canonical categories shown on the profile, in a fixed order.
CATEGORIES = [
    "Dynamic Programming",
    "Graph",
    "Data Structures",
    "Math",
    "Greedy",
    "Binary Search",
    "String",
    "DFS / BFS",
]

# Codeforces official tags -> canonical categories.
CF_TAG_CATEGORY = {
    "dp": ("Dynamic Programming",),
    "graphs": ("Graph",),
    "trees": ("Graph",),
    "shortest paths": ("Graph",),
    "flows": ("Graph",),
    "graph matchings": ("Graph",),
    "2-sat": ("Graph",),
    "data structures": ("Data Structures",),
    "dsu": ("Data Structures",),
    "math": ("Math",),
    "number theory": ("Math",),
    "combinatorics": ("Math",),
    "probabilities": ("Math",),
    "geometry": ("Math",),
    "matrices": ("Math",),
    "fft": ("Math",),
    "chinese remainder theorem": ("Math",),
    "game theory": ("Math",),
    "greedy": ("Greedy",),
    "binary search": ("Binary Search",),
    "ternary search": ("Binary Search",),
    "strings": ("String",),
    "string suffix structures": ("String",),
    "hashing": ("String",),
    "dfs and similar": ("DFS / BFS",),
}

# Optional AtCoder tag mapping -> canonical categories. Both English and the
# Chinese tag names used by community datasets are accepted.
AC_TAG_CATEGORY = {
    "dp": ("Dynamic Programming",),
    "dynamic programming": ("Dynamic Programming",),
    "动态规划": ("Dynamic Programming",),
    "graph": ("Graph",),
    "graphs": ("Graph",),
    "图论": ("Graph",),
    "图": ("Graph",),
    "树": ("Graph",),
    "最短路": ("Graph",),
    "网络流": ("Graph",),
    "图匹配": ("Graph",),
    "data structure": ("Data Structures",),
    "data structures": ("Data Structures",),
    "数据结构": ("Data Structures",),
    "并查集": ("Data Structures",),
    "math": ("Math",),
    "数学": ("Math",),
    "数论": ("Math",),
    "组合数学": ("Math",),
    "概率论": ("Math",),
    "几何": ("Math",),
    "博弈论": ("Math",),
    "矩阵": ("Math",),
    "多项式": ("Math",),
    "线性代数": ("Math",),
    "高精度": ("Math",),
    "greedy": ("Greedy",),
    "贪心": ("Greedy",),
    "binary search": ("Binary Search",),
    "二分": ("Binary Search",),
    "string": ("String",),
    "strings": ("String",),
    "字符串": ("String",),
    "哈希": ("String",),
    "后缀数据结构": ("String", "Data Structures"),
    "dfs": ("DFS / BFS",),
    "bfs": ("DFS / BFS",),
    "search": ("DFS / BFS",),
    "搜索": ("DFS / BFS",),
}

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


def nice_step(raw):
    if raw <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(raw))
    for multiplier in (1, 2, 2.5, 5, 10):
        if raw <= multiplier * magnitude:
            return multiplier * magnitude
    return 10 * magnitude


def write_rating_svg(title, points, filename, color):
    w, h, left, right, top, bottom = 900, 280, 65, 24, 48, 48
    values = [p[1] for p in points] or [0]
    low = max(0, min(values) - 100)
    high = max(values) + 100
    if high == low:
        high += 1
    plotted = points[-120:] or [(0, low)]
    coords = []
    for i, (_, value) in enumerate(plotted):
        x = left + i * (w - left - right) / max(1, len(plotted) - 1)
        y = top + (high - value) * (h - top - bottom) / (high - low)
        coords.append((x, y))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    grid = []
    for i in range(5):
        tick = low + (high - low) * i / 4
        y = top + (high - tick) * (h - top - bottom) / (high - low)
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{w - right}" y2="{y:.1f}" stroke="#e5e7eb"/>'
            f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="12" fill="#6b7280">{tick:.0f}</text>'
        )
    circles = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>'
        for x, y in coords[-20:]
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(title)}">'
        f'<rect width="{w}" height="{h}" rx="12" fill="#fff"/>'
        f'<text x="{left}" y="28" font-family="Arial,sans-serif" font-size="18" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>'
        + "".join(grid) +
        f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="3" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        + circles +
        f'<text x="{left}" y="{h - 12}" font-size="11" fill="#6b7280">Oldest</text>'
        f'<text x="{w - right}" y="{h - 12}" text-anchor="end" font-size="11" '
        f'fill="#6b7280">Latest · {len(points):,} rated contests</text></svg>'
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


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
    width = left + weeks * pitch + 14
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
        f'<rect width="{width}" height="{height}" rx="12" fill="#fff"/>'
        f'<text x="{left}" y="27" font-family="Arial,sans-serif" font-size="17" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>'
        f'<text x="{left}" y="46" font-family="Arial,sans-serif" font-size="11" '
        f'fill="#6b7280">{esc(subtitle)}</text>'
        + "".join(month_labels) + weekday_labels + "".join(cells) + "".join(legend) +
        "</svg>"
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def write_histogram_svg(title, entries, filename, color, subtitle=""):
    """Vertical histogram. ``entries`` is ``(axis label, count, full label)``."""
    width, height = 900, 340
    left, right, top, bottom = 56, 24, 64, 62
    plot_w, plot_h = width - left - right, height - top - bottom
    maximum = max((count for _, count, _ in entries), default=0)
    if maximum <= 4:
        axis_max, divisions = 4, 4
    else:
        step = max(1, math.ceil(nice_step(maximum / 5.0)))
        axis_max, divisions = step * 5, 5

    grid = []
    for i in range(divisions + 1):
        value = axis_max * i / divisions
        y = top + plot_h - plot_h * i / divisions
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" stroke="#eef1f5"/>'
            f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#6b7280">{value:g}</text>'
        )

    bars = []
    slot = plot_w / max(1, len(entries))
    bar_w = min(54.0, slot * 0.62)
    for i, (axis_label, count, full_label) in enumerate(entries):
        center = left + slot * (i + 0.5)
        x = center - bar_w / 2
        bar_h = plot_h * count / axis_max
        y = top + plot_h - bar_h
        if count:
            bars.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
                f'rx="3" fill="{color}"><title>{esc(full_label)}: {count:,} problems</title></rect>'
                f'<text x="{center:.1f}" y="{y - 6:.1f}" text-anchor="middle" '
                f'font-size="10" fill="#374151">{count:,}</text>'
            )
        else:
            bars.append(
                f'<text x="{center:.1f}" y="{top + plot_h - 6:.1f}" text-anchor="middle" '
                f'font-size="10" fill="#9ca3af">0</text>'
            )
        bars.append(
            f'<text x="{center:.1f}" y="{top + plot_h + 18:.1f}" text-anchor="middle" '
            f'font-size="10" fill="#6b7280">{esc(axis_label)}</text>'
        )

    empty = ""
    if maximum == 0:
        empty = (
            f'<text x="{width / 2:.1f}" y="{top + plot_h / 2:.1f}" text-anchor="middle" '
            f'font-size="13" fill="#9ca3af">No solved problems yet</text>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">'
        f'<rect width="{width}" height="{height}" rx="12" fill="#fff"/>'
        f'<text x="{left}" y="28" font-family="Arial,sans-serif" font-size="18" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>'
        f'<text x="{left}" y="48" font-family="Arial,sans-serif" font-size="11" '
        f'fill="#6b7280">{esc(subtitle)}</text>'
        + "".join(grid) +
        f'<line x1="{left}" y1="{top + plot_h}" x2="{width - right}" y2="{top + plot_h}" '
        f'stroke="#d1d5db"/>'
        + "".join(bars) + empty + "</svg>"
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def write_tags_svg(title, counts, filename, color, subtitle=""):
    """Compact horizontal category chart, sized for two side-by-side panels."""
    rows = list(CATEGORIES) + ["Unclassified"]
    width = 440
    left, top, row_h, bottom = 14, 62, 27, 16
    height = top + len(rows) * row_h + bottom
    bar_x, bar_max = 142, 252
    maximum = max((counts.get(row, 0) for row in rows), default=0)

    bars = []
    for i, category in enumerate(rows):
        y = top + i * row_h
        value = counts.get(category, 0)
        fill = "#9ca3af" if category == "Unclassified" else color
        bar_w = max(2.0, bar_max * value / maximum) if value and maximum else 0
        bars.append(
            f'<text x="{left}" y="{y + 13}" font-family="Arial,sans-serif" '
            f'font-size="11.5" fill="#374151">{esc(category)}</text>'
            f'<rect x="{bar_x}" y="{y + 3}" width="{bar_max}" height="14" rx="4" fill="#f1f5f9"/>'
        )
        if value:
            bars.append(
                f'<rect x="{bar_x}" y="{y + 3}" width="{bar_w:.1f}" height="14" rx="4" '
                f'fill="{fill}"><title>{esc(category)}: {value:,} problems</title></rect>'
            )
        bars.append(
            f'<text x="{width - left}" y="{y + 14}" text-anchor="end" '
            f'font-size="11" fill="#374151">{value:,}</text>'
        )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">'
        f'<rect width="{width}" height="{height}" rx="12" fill="#fff"/>'
        f'<text x="{left}" y="26" font-family="Arial,sans-serif" font-size="15" '
        f'font-weight="700" fill="#111827">{esc(title)}</text>'
        f'<text x="{left}" y="45" font-family="Arial,sans-serif" font-size="10.5" '
        f'fill="#6b7280">{esc(subtitle)}</text>'
        + "".join(bars) + "</svg>"
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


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


def category_counts(tag_lists, mapping):
    counts = Counter()
    classified = total = 0
    for tags in tag_lists:
        total += 1
        categories = set()
        for tag in tags:
            categories.update(mapping.get(str(tag).strip().lower(), ()))
        if categories:
            classified += 1
        for category in categories:
            counts[category] += 1
    counts["Unclassified"] = total - classified
    return counts, classified, total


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

    cf_bins = Counter()
    for record in cf_solved.values():
        rating_value = record["problem"].get("rating")
        if isinstance(rating_value, (int, float)):
            if rating_value >= 3600:
                bucket = 3600
            elif rating_value < 800:
                bucket = 800
            else:
                bucket = int(rating_value) // 200 * 200
        else:
            bucket = None
        cf_bins[bucket] += 1

    cf_entries = [
        (str(bucket), cf_bins.get(bucket, 0), f"{bucket}–{bucket + 199}")
        for bucket in range(800, 3600, 200)
    ]
    cf_entries.append(("3600+", cf_bins.get(3600, 0), "3600+"))
    cf_entries.append(("Unrated", cf_bins.get(None, 0), "Unrated"))

    ac_bins = Counter()
    for pid in ac_solved:
        model = models.get(pid, {}) if isinstance(models, dict) else {}
        difficulty = model.get("difficulty") if isinstance(model, dict) else None
        if isinstance(difficulty, (int, float)):
            difficulty = int(difficulty)
            if difficulty < 0:
                bucket = 0
            elif difficulty >= 3600:
                bucket = 3600
            else:
                bucket = difficulty // 400 * 400
        else:
            bucket = None
        ac_bins[bucket] += 1

    ac_entries = [
        (str(bucket), ac_bins.get(bucket, 0), f"{bucket}–{bucket + 399}")
        for bucket in range(0, 3600, 400)
    ]
    ac_entries.append(("3600+", ac_bins.get(3600, 0), "3600+"))
    ac_entries.append(("Unrated", ac_bins.get(None, 0), "Unrated"))

    cf_counts, cf_classified, _ = category_counts(
        [record["problem"].get("tags", []) for record in cf_solved.values()],
        CF_TAG_CATEGORY,
    )
    ac_tag_map = load_atcoder_tags()
    ac_counts, ac_classified, _ = category_counts(
        [ac_tag_map.get(pid.lower(), []) for pid in ac_solved],
        AC_TAG_CATEGORY,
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

    cf_current, cf_peak = info.get("rating"), info.get("maxRating")
    ac_current = ac_points[-1][1] if ac_points else None
    ac_peak = max((point[1] for point in ac_points), default=None)
    now = datetime.now(timezone.utc)
    updated = now.strftime("%Y-%m-%d %H:%M UTC")
    asset_version = now.strftime("%Y%m%d%H%M")

    def asset(name):
        # Bust GitHub's image proxy cache when the committed SVG changes.
        return f"assets/{name}?v={asset_version}"

    def rating(value):
        return f"{int(value):,}" if isinstance(value, (int, float)) else "Unrated"

    def number(value):
        return f"{int(value):,}" if isinstance(value, (int, float)) else "—"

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
        "## Codeforces Statistics",
        "",
        f"**Handle:** [`{CF}`](https://codeforces.com/profile/{CF}) · "
        f"**Rank:** {md(info.get('rank') or 'Unranked')}",
        "",
        "| Current rating | Peak rating | Solved problems |",
        "| ---: | ---: | ---: |",
        f"| **{rating(cf_current)}** | **{rating(cf_peak)}** | **{number(len(cf_solved))}** |",
        "",
        "### Rating History",
        "",
        f"![Codeforces rating history]({asset('codeforces-rating.svg')})",
        "",
        "### Problem Solving Heatmap",
        "",
        f"![Codeforces problem solving heatmap]({asset('codeforces-heatmap.svg')})",
        "",
        "### Problem Rating Distribution",
        "",
        f"![Codeforces problem rating distribution]({asset('codeforces-difficulty.svg')})",
        "",
        "## AtCoder Statistics",
        "",
        f"**Handle:** [`{AC}`](https://atcoder.jp/users/{AC})",
        "",
        "| Current rating | Peak rating | Solved problems |",
        "| ---: | ---: | ---: |",
        f"| **{rating(ac_current)}** | **{rating(ac_peak)}** | **{number(len(ac_solved))}** |",
        "",
        "### Rating History",
        "",
        f"![AtCoder rating history]({asset('atcoder-rating.svg')})",
        "",
        "### Problem Solving Heatmap",
        "",
        f"![AtCoder problem solving heatmap]({asset('atcoder-heatmap.svg')})",
        "",
        "### Problem Difficulty Distribution",
        "",
        f"![AtCoder problem difficulty distribution]({asset('atcoder-difficulty.svg')})",
        "",
        "## Algorithm Categories",
        "",
        f"<sub>Codeforces: {cf_classified:,} of {len(cf_solved):,} solved problems "
        "mapped from official problem tags. "
        f"AtCoder: {ac_classified:,} of {len(ac_solved):,} solved problems covered by "
        "the optional tag mapping; unmapped problems are counted as Unclassified.</sub>",
        "",
        "<sub>A problem can belong to more than one category, so category counts do not "
        "add up to the solved total. `Unclassified` contains solved problems without a "
        "mapped category.</sub>",
        "",
        "| Codeforces | AtCoder |",
        "| --- | --- |",
        f"| ![Codeforces algorithm categories]({asset('codeforces-tags.svg')}) | "
        f"![AtCoder algorithm categories]({asset('atcoder-tags.svg')}) |",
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
        "<sub>Heatmaps cover the last 52 weeks in UTC. Hover a cell to see the date, "
        "number of problems, and problem names.</sub>",
    ]

    write_rating_svg("Codeforces · Rating History", cf_points, "codeforces-rating.svg", "#1f6feb")
    write_rating_svg("AtCoder · Rating History", ac_points, "atcoder-rating.svg", "#0f9d78")
    write_heatmap_svg(
        "Codeforces · Problem Solving Heatmap", cf_activity,
        "codeforces-heatmap.svg", CF_HEATMAP_COLORS,
    )
    write_heatmap_svg(
        "AtCoder · Problem Solving Heatmap", ac_activity,
        "atcoder-heatmap.svg", AC_HEATMAP_COLORS,
    )
    write_histogram_svg(
        "Codeforces · Problem Rating Distribution", cf_entries,
        "codeforces-difficulty.svg", "#1f6feb",
        "Official Codeforces problem rating · 200-point buckets",
    )
    write_histogram_svg(
        "AtCoder · Problem Difficulty Distribution", ac_entries,
        "atcoder-difficulty.svg", "#0f9d78",
        "AtCoder Problems estimated difficulty · 400-point buckets",
    )
    write_tags_svg(
        "Codeforces · Algorithm Categories", cf_counts,
        "codeforces-tags.svg", "#8250df",
        f"Official problem tags · {cf_classified:,} classified",
    )
    write_tags_svg(
        "AtCoder · Algorithm Categories", ac_counts,
        "atcoder-tags.svg", "#0f9d78",
        f"Optional tag mapping · {ac_classified:,} classified",
    )

    return "\n".join(lines), {
        "generated_at_utc": updated,
        "codeforces_solved": len(cf_solved),
        "atcoder_solved": len(ac_solved),
        "total_solved": len(cf_solved) + len(ac_solved),
        "codeforces_rating": cf_current,
        "codeforces_peak_rating": cf_peak,
        "atcoder_rating": ac_current,
        "atcoder_peak_rating": ac_peak,
        "codeforces_tags_classified": cf_classified,
        "atcoder_tags_classified": ac_classified,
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
