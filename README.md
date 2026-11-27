# Steam 综合评分排行

按好评率和好评数给全部 Steam 游戏打分排名的静态网站，GitHub Actions 每天自动抓取、重建并发布到 GitHub Pages。

## 评分

```
综合分 = 可信好评率(%) + 1.5 × log10(好评数)
```

- **可信好评率**：好评率的 95% Wilson 置信下限，评价越少压得越低。
- **1.5 × log10(好评数)**：好评数每多 10 倍，相当于好评率高 1.5 个百分点。

数据来自 Steam 官方商店接口 `IStoreQueryService/Query`（不需要 API key），是全部语言、全部地区的评价。Steam 只返回向下取整的整数好评率，好评数由评价数和这个百分比反推。

## 文件

| 文件 | 作用 |
|---|---|
| `steam_rating_rank.py` | 抓取全部游戏（约 200 次请求、8 分钟），检查数据完整性，计算排名并输出 CSV |
| `build_site.py` | 用抓到的数据生成 `_site/`（网页、`data.json`、完整 CSV） |
| `site/index.html` | 网页本体 |
| `tags.json` | Steam 标签中文名，标签接口不可用时的备份 |
| `.github/workflows/update.yml` | 每天 04:17 UTC 运行，也可以在 Actions 页面手动运行 |

## 本地运行

```
pip install requests
python steam_rating_rank.py     # 抓取并排名
python build_site.py            # 生成 _site/
python -m http.server -d _site  # 打开 http://localhost:8000
```

换权重不用重新抓取：`python steam_rating_rank.py --rank-only --weight 2`。
