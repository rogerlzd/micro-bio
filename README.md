# micro-bio

**Microbiology · Synthetic Biology · Bioinformatics Figure Gallery**

开放获取（OA）论文主图 / 图形摘要灵感画廊。流程模仿 [Top-Conf Figure Gallery](https://topconf-paper-figure-gallery.cn/)，领域换成微生物学、合成生物学与生物信息学。

第一期目标：**约 1000 张**设计型主图 · **仅 OA** · 含 *Nature Communications*。

## 现状

| 阶段 | 状态 |
|------|------|
| 仓库骨架 / 文档 / 静态画廊 | ✅ |
| Europe PMC OA 候选池脚本 | ✅ `scripts/build_pool.py`（~1000 候选） |
| 种子 DOI + 批量裁 Figure 1 | ✅ 本波画廊 **73** 张；失败清单见 [`data/MANUAL_DOWNLOADS.md`](data/MANUAL_DOWNLOADS.md) |
| PDF 下载 + Figure 1 裁剪 | ✅ `scripts/extract_figures.py` / `batch_crop_seeds.py` |
| 装配画廊 JSON | ✅ `scripts/assemble_gallery.py` |
| 人工复核联系表 | ⏳ 待过图 |
| FigureForge 检索增强出图 | ⏳ 第二期 |

## 期刊范围（Phase 1）

Nature Communications · Nature Microbiology · Microbiome · mBio · ISME Journal · Nature Biotechnology · Nucleic Acids Research · Bioinformatics · Genome Biology · ACS Synthetic Biology

配置见 [`data/venues.json`](data/venues.json)。细则见 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)。

## 快速开始

```bash
git clone https://github.com/rogerlzd/micro-bio.git
cd micro-bio
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) 拉 OA 候选池
python scripts/build_pool.py

# 2) 试裁 50 张
python scripts/extract_figures.py --limit 50

# 3) 装配画廊并本地预览
python scripts/assemble_gallery.py
python -m http.server 8000
```

浏览器打开 <http://localhost:8000>。

## 视觉模式

`mechanism` · `pathway` · `workflow` · `framework` · `taxonomy` · `graphical-abstract`

不收默认柱状图、火山图、纯热图、单独凝胶、无标注显微照片墙。

## 你需要提供什么

见 [`docs/HELP_NEEDED.md`](docs/HELP_NEEDED.md)。最少：一份 50–200 篇「好主图」种子 DOI 列表。

## 版权

只索引 OA 图片；版权归原作者与出版方。下架政策见 [`docs/IMAGES_POLICY.md`](docs/IMAGES_POLICY.md)。

## 许可

代码：MIT（[`LICENSE`](LICENSE)）。图片：遵循原文开放许可，不随本仓库转让版权。
