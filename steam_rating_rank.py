#!/usr/bin/env python3
"""Rank every Steam game by a score built from 好评率 (positive rate) and 好评数 (positive count).

Data source: Steam's own store query API, IStoreQueryService/Query.
- No API key needed.
- The review numbers are "summary_filtered": every language and region
  (totals match SteamSpy's all-language counts). The field name suggests
  off-topic review-bomb periods are excluded, but that is not verified.
- Steam returns the positive percentage truncated (floored) to a whole number.
  All 124,826 reviewed games are consistent with flooring and about 25,000
  are not consistent with rounding. So the positive count k satisfies
  pct*n <= 100*k < (pct+1)*n. That pins k down exactly when n is up to
  about 100 (~80% of all games); for bigger games the midpoint is used, so
  their rate is only known to +-0.5 points.

Score:
    综合分 = 100 * WilsonLower95(好评数, 评价数) + weight * log10(好评数 + 1)
- The Wilson lower bound is the positive rate you can be 95% sure of; it is
  low when a game has only a handful of reviews.
- weight (default 1.5) is how many points of positive rate a 10x larger
  positive count is worth. 1.5 is the middle of the range (about 1.25-1.75)
  where the top 100 is all >= 96% positive and holds only a few games with
  under 5,000 reviews. Lower it to favour small well-loved games, raise it
  to favour big hits.

Usage:
    python3 steam_rating_rank.py                      # fetch everything, then rank
    python3 steam_rating_rank.py --rank-only --min-reviews 1000
"""
import argparse
import csv
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

QUERY_URL = "https://api.steampowered.com/IStoreQueryService/Query/v1/"
TAGS_URL = "https://store.steampowered.com/tagdata/populartags/schinese"
PAGE_SIZE = 1000
HERE = Path(__file__).resolve().parent
CACHE = HERE / "steam_games.jsonl"
META = HERE / "steam_fetch_meta.json"
TAGS_FALLBACK = HERE / "tags.json"
OUT_CSV = HERE / "steam_rating_rank.csv"
DEFAULT_WEIGHT = 1.5


def fetch_page(session, start):
    payload = {
        "query": {
            "start": start,
            "count": PAGE_SIZE,
            # sort 2 = appid ascending. The default order is not stable between
            # requests, so paging with it skips about a third of the games.
            "sort": 2,
            "filters": {"type_filters": {"include_games": True}},
        },
        "context": {"language": "english", "country_code": "US"},
        "data_request": {
            "include_reviews": True,
            "include_release": True,
            "include_basic_info": True,
            "include_tag_count": 5,
        },
    }
    for attempt in range(7):
        try:
            r = session.get(QUERY_URL, params={"input_json": json.dumps(payload)}, timeout=90)
            if r.status_code == 200:
                resp = r.json().get("response", {})
                if "metadata" in resp:
                    return resp
            print(f"  start={start}: HTTP {r.status_code}, retrying", file=sys.stderr)
        except (requests.RequestException, ValueError) as e:
            print(f"  start={start}: {e.__class__.__name__}, retrying", file=sys.stderr)
        time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f"page start={start} failed after retries")


def slim(item):
    reviews = (item.get("reviews") or {}).get("summary_filtered") or {}
    release = item.get("release") or {}
    basic = item.get("basic_info") or {}
    ts = release.get("steam_release_date") or release.get("original_release_date")
    return {
        "appid": item.get("appid") or item.get("id"),
        "name": item.get("name", ""),
        "reviews": reviews.get("review_count", 0),
        "pct": reviews.get("percent_positive", 0),
        "label": reviews.get("review_score_label", ""),
        "release": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else "",
        "coming_soon": bool(item.get("is_coming_soon")),
        "early_access": bool(item.get("is_early_access")),
        "free": bool(item.get("is_free")),
        "tagids": [t.get("tagid") for t in (item.get("tags") or [])][:5] or (item.get("tagids") or [])[:5],
        "developers": [d.get("name", "") for d in basic.get("developers") or []],
        "publishers": [p.get("name", "") for p in basic.get("publishers") or []],
        "url": "https://store.steampowered.com/" + item.get("store_url_path", f"app/{item.get('appid')}/"),
    }


def fetch_all():
    session = requests.Session()
    session.headers["User-Agent"] = "steam-rating-rank/1.0"
    games = {}
    started = datetime.now(timezone.utc)
    first = fetch_page(session, 0)
    total = first["metadata"]["total_matching_records"]
    first_ids = [it.get("appid") or it.get("id") for it in first.get("store_items", [])]
    print(f"Steam reports {total:,} games; fetching {math.ceil(total / PAGE_SIZE)} pages")
    for start in range(0, total, PAGE_SIZE):
        resp = first if start == 0 else fetch_page(session, start)
        for item in resp.get("store_items", []):
            if item.get("success", 1) == 1 and (item.get("appid") or item.get("id")):
                g = slim(item)
                games[g["appid"]] = g
        if (start // PAGE_SIZE) % 20 == 0:
            print(f"  {start:>7,} / {total:,}  unique so far: {len(games):,}")
        time.sleep(1.0)
    print(f"Fetched {len(games):,} unique games (Steam total {total:,})")

    # Refuse to save a bad snapshot, so a failed day keeps yesterday's data.
    reviewed = sum(1 for g in games.values() if g["reviews"] > 0 and not g["coming_soon"])
    problems = []
    if len(games) < 0.995 * total:
        problems.append(f"only {len(games):,} of {total:,} games came back (paging broke?)")
    if first_ids != sorted(first_ids):
        problems.append("page 0 is not in appid order (sort=2 changed meaning?)")
    if reviewed < 100_000:
        problems.append(f"only {reviewed:,} games have reviews (expected 100,000+)")
    if problems:
        raise SystemExit("Fetch looks wrong, not saving: " + "; ".join(problems))

    with CACHE.open("w", encoding="utf-8") as f:
        for g in games.values():
            f.write(json.dumps(g, ensure_ascii=False) + "\n")
    META.write_text(json.dumps({"fetched_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"), "steam_total": total,
                                "unique": len(games), "reviewed": reviewed}), encoding="utf-8")
    return list(games.values())


def positive_range(pct, n):
    """Positive counts k consistent with Steam's floored percentage."""
    lo = -(-pct * n // 100)
    hi = min(n, -(-(pct + 1) * n // 100) - 1)
    if lo > hi:  # never seen in the data; fall back to the midpoint rate
        lo = hi = round(min(pct + 0.5, 100) * n / 100)
    return lo, hi


def wilson_lower(pos, n, z=1.96):
    """Lower bound of the 95% Wilson score interval for the positive rate."""
    if n <= 0:
        return 0.0
    p = pos / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def combined_score(pos, n, weight):
    return 100 * wilson_lower(pos, n) + weight * math.log10(pos + 1)


def load_tag_names():
    """Chinese tag names from the store; falls back to the committed tags.json."""
    try:
        tags = requests.get(TAGS_URL, timeout=30).json()
        if len(tags) > 100:
            return {t["tagid"]: t["name"] for t in tags}
    except Exception as e:
        print(f"Tag names unavailable ({e.__class__.__name__}), using {TAGS_FALLBACK.name}", file=sys.stderr)
    try:
        return {t["tagid"]: t["name"] for t in json.loads(TAGS_FALLBACK.read_text(encoding="utf-8"))}
    except Exception:
        return {}


def ranked_games(games, weight=DEFAULT_WEIGHT, min_reviews=1):
    """Released games with reviews, best first, each with pos_lo/pos_hi/pos/score added."""
    rows = [g for g in games if g["reviews"] >= max(min_reviews, 1) and not g["coming_soon"]]
    for g in rows:
        lo, hi = positive_range(g["pct"], g["reviews"])
        g["pos_lo"], g["pos_hi"], g["pos"] = lo, hi, (lo + hi) / 2
        g["score"] = combined_score(g["pos"], g["reviews"], weight)
    rows.sort(key=lambda g: (g["score"], g["reviews"]), reverse=True)
    return rows


def rank(games, min_reviews, weight, tag_names=None):
    tag_names = load_tag_names() if tag_names is None else tag_names
    rows = ranked_games(games, weight, min_reviews)

    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["排名", "appid", "游戏", "综合分", "好评率%(Steam,向下取整)", "评价总数", "好评数",
                    "好评数范围(不精确时)", "可信好评率%(Wilson下限)", "Steam评级",
                    "发行日期", "抢先体验", "免费", "标签", "开发商", "发行商", "商店链接"])
        for i, g in enumerate(rows, 1):
            n, pos = g["reviews"], g["pos"]
            w.writerow([
                i, g["appid"], g["name"], f"{g['score']:.2f}", g["pct"], n, round(pos),
                "" if g["pos_lo"] == g["pos_hi"] else f"{g['pos_lo']}-{g['pos_hi']}",
                f"{100 * wilson_lower(pos, n):.2f}", g["label"], g["release"],
                "是" if g["early_access"] else "", "是" if g["free"] else "",
                " / ".join(tag_names.get(t, str(t)) for t in g["tagids"]),
                ", ".join(g["developers"]), ", ".join(g["publishers"]), g["url"],
            ])
    print(f"Wrote {len(rows):,} games (>= {max(min_reviews, 1):,} reviews, weight {weight:g}) to {OUT_CSV}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rank-only", action="store_true", help="re-rank from the cached steam_games.jsonl")
    ap.add_argument("--weight", type=float, default=DEFAULT_WEIGHT,
                    help="points of positive rate a 10x larger positive count is worth (default 1.5)")
    ap.add_argument("--min-reviews", type=int, default=1, help="skip games with fewer reviews (default 1)")
    args = ap.parse_args()

    if args.rank_only:
        games = [json.loads(line) for line in CACHE.open(encoding="utf-8")]
    else:
        games = fetch_all()
    rows = rank(games, args.min_reviews, args.weight)
    for i, g in enumerate(rows[:20], 1):
        print(f"{i:3} {g['score']:7.2f}  {g['pct']:3d}%  {g['reviews']:>10,}  {g['name']}")


if __name__ == "__main__":
    main()
