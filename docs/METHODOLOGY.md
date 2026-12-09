# Methodology · 微生物学主图筛选管线

本项目模仿 [Top-Conf Figure Gallery](https://github.com/qwdwqfwq/topconf-paper-figure-gallery) 的流程，但领域改为：

- 微生物学（microbiology）
- 合成生物学（synthetic biology）
- 生物信息学（bioinformatics）

第一期目标约 **1000** 张设计型主图；**仅 OA**。

## 管线

```
Europe PMC OA 候选池
  → 下载 OA PDF
  → 裁 Figure 1 / Graphical abstract
  → 设计感打分 + 去重
  → 人工联系表复核
  → data/figures.json + 静态画廊
  →（后续）FigureForge 检索增强出图
```

## 期刊（Phase 1）

见 `data/venues.json`：

| ID | 期刊 | 备注 |
|---|---|---|
| natcommun | Nature Communications | 用主题词限制到微生物学 / 合成生物学 / 生物信息学 |
| natmicrobiol | Nature Microbiology | 领域期刊 |
| microbiome | Microbiome | BMC，OA 友好 |
| mbio | mBio | ASM OA |
| ismej | ISME Journal | 微生物生态 |
| natbiotech | Nature Biotechnology | 主题过滤 |
| nar | Nucleic Acids Research | 生物信息工具 / 资源 |
| bioinformatics | Bioinformatics | 方法与流程 |
| genomebiol | Genome Biology | 组学 / 微生物相关主题过滤 |
| acssynbio | ACS Synthetic Biology | 合成生物学 |

## 视觉模式（生物版）

| ID | 含义 |
|---|---|
| mechanism | 机制示意 |
| pathway | 通路 / 代谢网络 |
| workflow | 实验或分析流程 |
| framework | 系统 / 平台框架 |
| taxonomy | 分类 / 数据全景 |
| graphical-abstract | 图形摘要主视觉 |

## 明确拒绝

默认统计图、火山图、纯热图、单独凝胶、无标注显微照片墙、整页表格、软件截图。

## 复现命令

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/build_pool.py
python scripts/extract_figures.py --limit 50
python scripts/assemble_gallery.py
python -m http.server 8000
# open http://localhost:8000
```
