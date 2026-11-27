#!/usr/bin/env python3
"""Build the static website in _site/ from the cached Steam snapshot.

Run steam_rating_rank.py first (it fetches the data); this script then writes
    _site/index.html            the page (copied from site/index.html)
    _site/data.json             every released game with reviews, best first
    _site/steam_rating_rank.csv the full ranking for download
"""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import steam_rating_rank as r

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
    for g in rows:  # position in this list is the rank, so every game must be included
        ti = []
        for t in g["tagids"][:3]:
            if t in tag_names:
                if t not in tag_idx:
                    tag_idx[t] = len(tag_list)
                    tag_list.append(tag_names[t])
                ti.append(tag_idx[t])
        year = int(g["release"][:4]) if g["release"] else 0
        data.append([g["appid"], g["name"], g["reviews"], round(g["score"], 2), g["pct"], year, ti])

    OUT.mkdir(exist_ok=True)
    payload = {
        "updated": meta["fetched_at"],
        "weight": r.DEFAULT_WEIGHT,
        "reviewed": len(rows),
        "tags": tag_list,
        "rows": data,
    }
    (OUT / "data.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copy(HERE / "site" / "index.html", OUT / "index.html")
    shutil.copy(r.OUT_CSV, OUT / r.OUT_CSV.name)
    print(f"Site built in {OUT}: {len(data):,} games, data from {meta['fetched_at']}")


if __name__ == "__main__":
    main()
