#!/usr/bin/env python3
"""Update the GitHub Profile README with public Codeforces and AtCoder statistics."""
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA, ASSETS = ROOT / "data", ROOT / "assets"
CF = os.getenv("CODEFORCES_HANDLE", "Serpent_01")
AC = os.getenv("ATCODER_HANDLE", "Basking")
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "hugohu31-cp-profile/1.0", "Accept": "application/json"})
TIMEOUT = 40
_last_cf = 0.0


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
    if not isinstance(history, list) or not isinstance(models, dict):
        raise RuntimeError("Unexpected AtCoder rating/difficulty response")
    save(DATA / "atcoder_submissions.json", submissions)
    save(DATA / "atcoder_rating.json", history)
    save(DATA / "atcoder_problem_models.json", models)
    return history, submissions, models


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


def write_rating_svg(title, points, filename, color):
    w, h, left, right, top, bottom = 900, 300, 65, 24, 48, 48
    values = [p[1] for p in points] or [0]
    low, high = min(0, min(values)), max(1000, max(values))
    if high == low:
        high += 1
    plotted = points[-120:] or [(0, 0)]
    coords = []
    for i, (_, value) in enumerate(plotted):
        x = left + i * (w-left-right) / max(1, len(plotted)-1)
        y = top + (high-value) * (h-top-bottom) / (high-low)
        coords.append((x, y))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    grid = []
    for i in range(5):
        tick = low + (high-low)*i/4
        y = top + (high-tick)*(h-top-bottom)/(high-low)
        grid.append(f'<line x1="{left}" y1="{y:.1f}" x2="{w-right}" y2="{y:.1f}" stroke="#e5e7eb"/><text x="{left-10}" y="{y+4:.1f}" text-anchor="end" font-size="12" fill="#6b7280">{tick:.0f}</text>')
    circles = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>' for x,y in coords[-20:])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {w} {h}" role="img" aria-label="{title}">'
        f'<rect width="{w}" height="{h}" rx="12" fill="#fff"/>'
        f'<text x="{left}" y="28" font-family="Arial,sans-serif" font-size="18" font-weight="700" fill="#111827">{title}</text>'
        + "".join(grid) +
        f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
        + circles +
        f'<text x="{left}" y="{h-12}" font-size="11" fill="#6b7280">Oldest</text>'
        f'<text x="{w-right}" y="{h-12}" text-anchor="end" font-size="11" fill="#6b7280">Latest · {len(points)} contests</text></svg>'
    )
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def write_bar_svg(title, counter, filename, color, limit=14):
    entries = sorted(counter.items(), key=lambda x: (x[0] == "No model", x[0]))[:limit]
    width, row_h, top = 900, 34, 58
    height = max(120, top + len(entries)*row_h + 24)
    maximum = max([v for _,v in entries] or [1])
    rows = []
    for i, (label, value) in enumerate(entries):
        y = top + i*row_h
        bw = max(2, 650*value/maximum)
        rows.append(f'<text x="24" y="{y+19}" font-family="Arial,sans-serif" font-size="13" fill="#374151">{label}</text><rect x="210" y="{y+4}" width="{bw:.1f}" height="20" rx="5" fill="{color}"/><text x="{220+bw:.1f}" y="{y+19}" font-size="12" fill="#374151">{value}</text>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" role="img" aria-label="{title}"><rect width="{width}" height="{height}" rx="12" fill="#fff"/><text x="24" y="30" font-family="Arial,sans-serif" font-size="18" font-weight="700" fill="#111827">{title}</text>{"".join(rows)}</svg>'
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def generate(cf, ac):
    info, cf_history, cf_subs = cf
    ac_history, ac_subs, models = ac
    cf_solved = {}
    for sub in cf_subs:
        p = sub.get("problem", {})
        if sub.get("verdict") == "OK" and isinstance(p, dict):
            cf_solved.setdefault(cf_key(p), (p, sub))
    ac_solved = {}
    for sub in ac_subs:
        if sub.get("result") == "AC" and sub.get("problem_id"):
            ac_solved.setdefault(str(sub["problem_id"]), sub)

    cf_bins, cf_tags, ac_bins = Counter(), Counter(), Counter()
    for p, _ in cf_solved.values():
        r = p.get("rating")
        cf_bins[f"{int(r)//200*200}–{int(r)//200*200+199}" if isinstance(r, (int,float)) else "Unrated"] += 1
        cf_tags.update(str(t) for t in p.get("tags", []))
    for pid in ac_solved:
        model = models.get(pid, {})
        d = model.get("difficulty") if isinstance(model, dict) else None
        if isinstance(d, (int,float)):
            lo = max(0, int(d)//400*400)
            ac_bins[f"{lo}–{lo+399}"] += 1
        else:
            ac_bins["No model"] += 1

    cf_points = [(int(x.get("ratingUpdateTimeSeconds",0)), int(x.get("newRating",0))) for x in cf_history]
    ac_points = [p for x in ac_history if isinstance(x,dict) and (p := ac_rating_point(x)) is not None]
    cf_current, cf_peak = info.get("rating"), info.get("maxRating")
    ac_current = ac_points[-1][1] if ac_points else None
    ac_peak = max((p[1] for p in ac_points), default=None)
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def rating(v):
        return f"{int(v):,}" if isinstance(v,(int,float)) else "Unrated"

    def cf_contest_rows():
        out = []
        for x in reversed(cf_history[-5:]):
            delta = int(x.get("newRating",0))-int(x.get("oldRating",0))
            date = datetime.fromtimestamp(int(x.get("ratingUpdateTimeSeconds",0)),timezone.utc).strftime("%Y-%m-%d")
            name = str(x.get("contestName","Contest")).replace("|"," ")
            out.append(f'| {date} | [{name}](https://codeforces.com/contest/{x.get("contestId","")}) | {x.get("newRating","—")} ({delta:+d}) |')
        return out or ["| — | No rated contest data yet | — |"]

    def ac_contest_rows():
        out = []
        for x in reversed(ac_history[-5:]):
            point = ac_rating_point(x)
            date = datetime.fromtimestamp(point[0],timezone.utc).strftime("%Y-%m-%d") if point else "—"
            name = str(x.get("ContestName","Contest")).replace("|"," ")
            new, old = x.get("NewRating","—"), x.get("OldRating")
            change = f" ({int(new)-int(old):+d})" if isinstance(new,(int,float)) and isinstance(old,(int,float)) else ""
            link = f'https://atcoder.jp/contests/{x.get("ContestScreenName","")}'
            out.append(f"| {date} | [{name}]({link}) | {new}{change} |")
        return out or ["| — | No rated contest data yet | — |"]

    recent_cf = sorted(cf_solved.values(), key=lambda x:int(x[1].get("creationTimeSeconds",0)), reverse=True)[:5]
    recent_ac = sorted(ac_solved.items(), key=lambda x:int(x[1].get("epoch_second",0)), reverse=True)[:5]
    lines = [
        f"**Last updated:** {updated}", "",
        "| Platform | Handle | Current rating | Peak rating | Solved |",
        "|---|---|---:|---:|---:|",
        f"| [Codeforces](https://codeforces.com/profile/{CF}) | `{CF}` · {info.get('rank','Unranked')} | {rating(cf_current)} | {rating(cf_peak)} | {len(cf_solved):,} |",
        f"| [AtCoder](https://atcoder.jp/users/{AC}) | `{AC}` | {rating(ac_current)} | {rating(ac_peak)} | {len(ac_solved):,} |",
        f"| **Total** | | | | **{len(cf_solved)+len(ac_solved):,}** |", "",
        "### Rating history", "",
        "| Codeforces | AtCoder |", "|---|---|",
        "| ![Codeforces rating](assets/codeforces-rating.svg) | ![AtCoder rating](assets/atcoder-rating.svg) |", "",
        "### Solved problem difficulty", "",
        "| Codeforces · official problem rating | AtCoder · estimated difficulty |",
        "|---|---|",
        "| ![Codeforces difficulty](assets/codeforces-difficulty.svg) | ![AtCoder difficulty](assets/atcoder-difficulty.svg) |", "",
        "> AtCoder difficulty is estimated by AtCoder Problems, not an official AtCoder rating. Codeforces tags are available from its API; AtCoder tags are not included in this implementation.", "",
        "### Codeforces problem tags", "",
        "![Codeforces tags](assets/codeforces-tags.svg)", "",
        "### Recent rated contests", "",
        "**Codeforces**", "",
        "| Date (UTC) | Contest | New rating (change) |", "|---|---|---:|",
    ]
    lines += cf_contest_rows()
    lines += ["", "**AtCoder**", "", "| Date (UTC) | Contest | New rating (change) |", "|---|---|---:|"]
    lines += ac_contest_rows()
    lines += ["", "### Recently solved", "", "**Codeforces**", ""]
    if recent_cf:
        for p, sub in recent_cf:
            cid, idx = p.get("contestId",""), p.get("index","")
            sublink = f'https://codeforces.com/contest/{cid}/submission/{sub.get("id","")}' if cid else "https://codeforces.com/problemset"
            lines.append(f"- [{p.get('name',cf_key(p))}]({cf_url(p)}) · {p.get('rating','Unrated')} · [submission]({sublink})")
    else:
        lines.append("- No accepted submissions found.")
    lines += ["", "**AtCoder**", ""]
    if recent_ac:
        for pid, sub in recent_ac:
            model = models.get(pid,{})
            d = model.get("difficulty") if isinstance(model,dict) else None
            dtext = str(round(d)) if isinstance(d,(int,float)) else "No model"
            contest = pid.split("_",1)[0]
            lines.append(f'- [{pid}]({ac_url(pid)}) · difficulty {dtext} · [submission](https://atcoder.jp/contests/{contest}/submissions/{sub.get("id","")})')
    else:
        lines.append("- No accepted submissions found.")
    lines += [
        "", "### Counting notes", "",
        f"- Unique accepted problems: Codeforces **{len(cf_solved):,}**, AtCoder **{len(ac_solved):,}**. Multiple AC submissions for one problem count once.",
        "- Codeforces tag distribution counts each uniquely solved problem once per tag.",
        "- AtCoder difficulty is a community estimate; problems without a model are counted as `No model`.",
        "- Only public contest and submission data is used. No account password or API key is required.",
    ]

    write_rating_svg("Codeforces rating history", cf_points, "codeforces-rating.svg", "#1f6feb")
    write_rating_svg("AtCoder rating history", ac_points, "atcoder-rating.svg", "#0f9d78")
    write_bar_svg("Codeforces solved problems by rating", cf_bins, "codeforces-difficulty.svg", "#1f6feb")
    write_bar_svg("AtCoder solved problems by estimated difficulty", ac_bins, "atcoder-difficulty.svg", "#0f9d78")
    write_bar_svg("Codeforces solved problems by tag", cf_tags, "codeforces-tags.svg", "#8250df")
    return "\n".join(lines), {
        "generated_at_utc": updated,
        "codeforces_solved": len(cf_solved),
        "atcoder_solved": len(ac_solved),
        "total_solved": len(cf_solved)+len(ac_solved),
        "codeforces_rating": cf_current,
        "atcoder_rating": ac_current,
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
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Update aborted; the README statistics section was not replaced.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
