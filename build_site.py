#!/usr/bin/env python3
"""Build the static website in _site/ from the cached Steam snapshot.

Run steam_rating_rank.py first (it fetches the data); this script then writes
    _site/index.html            the page (copied from site/index.html)
    _site/data.json             every game with >= SITE_MIN_REVIEWS reviews, best first
    _site/steam_rating_rank.csv the full ranking for download
"""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import steam_rating_rank as r

SITE_MIN_REVIEWS = 20  # ~60,000 games, ~1.5 MB gzipped; the CSV has everything
HERE = Path(__file__).resolve().parent
OUT = HERE / "_site"


def main():
    games = [json.loads(line) for line in r.CACHE.open(encoding="utf-8")]
    if r.META.exists():
        meta = json.loads(r.META.read_text(encoding="utf-8"))
    else:  # snapshot fetched before the meta file existed
        mtime = datetime.fromtimestamp(r.CACHE.stat().st_mtime, timezone.utc)
        meta = {"fetched_at": mtime.strftime("%Y-%m-%dT%H:%M:%SZ")}

    tag_names = r.load_tag_names()
    rows = r.rank(games, 1, r.DEFAULT_WEIGHT, tag_names)  # also writes the CSV

    tag_list, tag_idx, data = [], {}, []
    for rank, g in enumerate(rows, 1):
        if g["reviews"] < SITE_MIN_REVIEWS:
            continue
        ti = []
        for t in g["tagids"][:3]:
            if t in tag_names:
                if t not in tag_idx:
                    tag_idx[t] = len(tag_list)
                    tag_list.append(tag_names[t])
                ti.append(tag_idx[t])
        year = int(g["release"][:4]) if g["release"] else 0
        data.append([g["appid"], g["name"], g["reviews"], round(g["score"], 2), g["pct"], year, ti, rank])

    OUT.mkdir(exist_ok=True)
    payload = {
        "updated": meta["fetched_at"],
        "weight": r.DEFAULT_WEIGHT,
        "reviewed": len(rows),
        "floor": SITE_MIN_REVIEWS,
        "tags": tag_list,
        "rows": data,
    }
    (OUT / "data.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copy(HERE / "site" / "index.html", OUT / "index.html")
    shutil.copy(r.OUT_CSV, OUT / r.OUT_CSV.name)
    print(f"Site built in {OUT}: {len(data):,} games on the page, {len(rows):,} in the CSV, data from {meta['fetched_at']}")


if __name__ == "__main__":
    main()
