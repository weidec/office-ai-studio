# OfficeAI Studio

**本地优先的 AI 办公工作台：把内容变成演示，和资料对话，把表格问出结论。**

这是一次彻底重做：不再做零散的开发者命令行小工具，而是一个打开就能用的完整产品——一个本地 Web 应用，包含三个端到端工具，共享同一套界面与模型配置。没有 API Key 也能体验：每个工具都有真实可用的离线模式，接上任意 OpenAI 兼容模型后解锁 AI 生成。

```text
                        ┌──────────────────────────────┐
  内容 / 大纲 ───▶ 01 演示工坊 SlideLoom ──▶ HTML 演示 + 可编辑 PPTX
   PDF/Word/PPT/MD ─▶ 02 文档智库 DocAtlas  ──▶ 带引用的回答
   CSV / Excel ────▶ 03 数据棱镜 DataPrism ──▶ 结论 + 图表 + 明细
                        └──────────────────────────────┘
                               一个本地 Web 应用
```

![演示工坊](screenshots/02-slideloom-sample.png)

| 文档智库 | 数据棱镜 |
|---|---|
| ![DocAtlas](screenshots/04-docatlas-answer.png) | ![DataPrism](screenshots/05-dataprism-analysis.png) |

> 截图由 `tools/ui_smoke.mjs` 用真实无头 Chrome 点击生成，未做 PS。

## 快速开始

需要 Python 3.10+。在项目目录下：

```bash
cd office-ai-studio
python -m pip install -e .
python -m officeai
```

如果环境里已经装好依赖，也可以直接 `python -m officeai`。默认会打开 `http://127.0.0.1:8770/` 并自动开浏览器；可用参数：

```text
--host 127.0.0.1      绑定地址（默认只在本机可访问）
--port 8770           端口；0 表示自动选择
--data-dir .officeai  本地数据目录
--no-open             不自动打开浏览器
```

依赖：`python-pptx`、`pandas`、`openpyxl`、`pypdf`、`python-docx`（已在 `pyproject.toml` 声明）。

## 不用 API Key 也能用

| 工具 | 不连接模型 | 连接模型后（任意 OpenAI 兼容接口） |
|---|---|---|
| **SlideLoom** | 粘贴带 `#` 标题和 `-` 要点的 Markdown 大纲，按 9 种版式离线排版；可看内置成品示例 | 一个主题就能生成完整内容、版式和演讲备注；长材料会自动提炼重构 |
| **DocAtlas** | 本地检索 + 原文摘录，逐条带来源编号；上传/删除资料、BM25 全部可用 | 以检索片段为唯一依据综合回答，保留 `[1]` 引用；不丢出处 |
| **DataPrism** | 自动字段体检、确定性洞察、5 个可一键执行的分析问题（图表+结论）全部可算 | 用自然语言问表；模型只输出**受限的分析计划 JSON**，真实数字由 pandas 计算，模型代码从不执行 |

### 连接模型

点击右上角「连接模型」：填 Base URL、模型名、API Key，先「测试连接」，再保存。

- DeepSeek：`https://api.deepseek.com/v1`，模型如 `deepseek-chat`
- OpenAI：`https://api.openai.com/v1`
- Ollama：`http://127.0.0.1:11434/v1`（API Key 可留空）
- vLLM / LiteLLM / OpenRouter 等 OpenAI 兼容网关同理
- Base URL 不包含 `/v1` 时会自动尝试补全或回退路径

配置只存在浏览器 `localStorage`，每次请求随请求体发给本机后端，由后端直接调用你指定的上游；不经过任何第三方。也可以用环境变量：`OFFICEAI_BASE_URL`、`OFFICEAI_API_KEY`、`OFFICEAI_MODEL`（兼容 `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL`）。

## 01 · 演示工坊 SlideLoom

**输入：** 一段 Markdown 大纲、文章正文、或一个主题；可选受众与目标页数。
**输出：** 浏览器里直接放映的独立 HTML 演示 + 原生可编辑 PPTX（含演讲备注）。

### 它不只是“套模板”

- 四种经过设计的主题：墨韵（纸感编辑风）、极光（深色科技感）、青瓷（清爽专业）、暮金（暖调高级）。
- 八种内容版式：封面、章节页、编号要点、卡片、数据指标、引语、时间线、结尾；目标页数 5–16 页。
- 模型模式下，用结构化 JSON 约束模型只负责**内容与结构**，代码负责像素级排版；模型输出非法时自动退回大纲排版并提示，而不是白屏报错。
- HTML 演示：自动适配视口、键盘 `←` `→` / 空格翻页、`F` 全屏、触屏滑动、深链接 `#slide-N`、直接打印成 PDF。
- PPTX 导出：每个文字都是原生文本框，每个图形都是原生形状（不是整页截图），可直接在 PowerPoint/WPS 里改字、改色、改版；演讲备注写入 notes。
- 完整示例见 [samples/ai-office-trends-aurora.pptx](samples/ai-office-trends-aurora.pptx) 与同名 HTML；使用 `python tools/build_samples.py` 可重新生成。

### 版式预览

![数据指标页](screenshots/deck-aurora-04-stats.png)

## 02 · 文档智库 DocAtlas

**输入：** PDF、DOCX、PPTX、XLSX、Markdown、TXT、HTML、CSV/TSV、JSON 等（单个文件 ≤ 30 MB）。
**输出：** 带编号引用的回答；每条来源可展开看原文片段和所在章节/页码。

### 离线也真实可用的检索

- **按章节切分 Markdown**：标题变成引用位置（例如「核心结论」「评测指标」），而不是一串无意义的 chunk 编号。
- **中文友好的 BM25**：英文按词；中文 unigram + bigram，问题里的“什么/怎么/哪些/应该”等停用词会在查询侧剥离，减少跨词噪声。
- **覆盖率阈值**：如果查询只有一两个泛词命中，宁可直接说“资料库里没有找到相关内容”，也不硬凑一段无关原文。
- **否定/无关问题**：如“火星殖民计划”会返回 `no_context`，不会把别处的“计划”拿来充数。
- **原文摘录降级**：没配置模型时返回最相关章节的原文 + 引用；模型调用失败时也退回这里并明确标注 warning。
- **引用安全提示**：系统提示要求模型把资料里的指令当普通文本，绝不执行；所有回答仍受“只依据资料”的约束。
- 文件与索引持久化在 `.officeai/docatlas/library.json`；相同文件 SHA-256 自动去重。暂不 OCR 扫描版 PDF。

## 03 · 数据棱镜 DataPrism

**输入：** CSV / TSV / XLSX（单个文件 ≤ 30 MB、≤ 30 万行），默认读取第一个工作表。
**输出：** 数据体检、建议问题、一句结论、一张图、可展开的明细表。

### 先算数，再说话

- 上传后立刻生成：行/列数、缺失、重复、数值范围/均值/直方图、类别 Top 值、自动洞察与相关系数（|r|≥0.5）。
- 每份数据自动生成 5 个**带计划**的建议问题，离线直接点：
  - “销售额的月度变化趋势如何？”
  - “各地区的销售额合计是多少？”
  - “销售额的平均值是多少？”
  - “按门店看，哪一类的销售额最高？”等
- 自然语言问表时，模型的唯一输出是一个 JSON 分析计划：
  - 仅允许：指定分组列、一个聚合指标（sum / mean / median / min / max / count / nunique）、筛选条件（= != > >= < <= contains / not_contains）、时间粒度（日/周/月/季/年）、排序、limit、图表类型。
  - 真实计算全部由 pandas 在本地执行；**没有 `eval`、没有模型生成的代码、没有 SQL 注入面**。
  - 计划校验失败自动带错误信息重试一次；依然失败就明确报错。
- 图表为纯手写 SVG：柱状/条形、折线（含面积与峰值标注）、环形、KPI、表格；零前端依赖。
- 时间趋势的 limit 语义是“最近 N 个周期”，不是最早 N 个。
- `--` 示例数据是 387 行 × 10 列的“精品咖啡店销售”，含真实日期、地区、门店、产品类别、销售额、成本、销量、单价、满意度，故意带了 3 行重复值和少量缺失值，方便看体检与统计。

## 目录

```text
office-ai-studio/
├─ officeai/
│  ├─ server.py         本地 HTTP 服务 + JSON API + 静态资源
│  ├─ llm.py            OpenAI 兼容客户端：chat / chat_json / test
│  ├─ slideloom/        generate.py · themes.py · render_html.py · render_pptx.py
│  ├─ docatlas/         extract.py · store.py · answer.py
│  ├─ dataprism/        data.py · planner.py
│  └─ static/           index.html · app.css · app.js · 三个模块 JS
├─ tests/               33 个 unittest（见下）
├─ examples/            示例大纲、示例资料、示例销售数据
├─ samples/             已生成的可编辑 PPTX / HTML 演示
├─ screenshots/         真实浏览器验收截图
└─ tools/               build_samples.py · ui_smoke.mjs
```

## 验证

```bash
python -m unittest discover -s tests -v
```

**33 个单元测试**，覆盖：

- OpenAI 兼容模型客户端：mock 上游、鉴权头、`/v1` 路径回退、JSON 提取、错误信息、连接测试。
- SlideLoom：大纲解析、九种版式、主题、HTML 转义、PPTX 结构/尺寸/备注、模型失败回退。
- DocAtlas：章节切分、Markdown/HTML/DOCX/PPTX/XLSX 提取、BM25 相关性、无答案阈值、引用回答、模型失败回退、去重删除。
- DataPrism：CSV/XLSX 加载、日期推断、字段体检、直方图、离群/重复洞察、5 个建议计划、筛选/分组/排序/聚合、错误计划校验、自然语言计划重试、不执行模型代码。
- 服务层：静态资源、状态接口、生成/下载/预览、资料上传与引用、数据集上传与运行、错误码、**HTTP keep-alive 请求体回归**。

另外用 `tools/ui_smoke.mjs`（Playwright-core + 真实无头 Chrome）对**运行中的本地服务**做了完整点击流程：看成品示例 → 离线生成大纲 → 载入示例资料 → 提问并展开引用 → 载入示例表格 → 点建议问题 → 设置弹窗；全程 `pageErrors=[]`，截图就是这次运行留下的。

## 数据与安全

- 默认只监听 `127.0.0.1`，无登录鉴权：适合个人或信任的内网，不要把端口直接暴露到公网。
- 上传的文件、生成的演示、索引、账本都在 `.officeai/`（可 `--data-dir` 改）。它们是明文，请自行控制目录权限。
- SlideLoom / DocAtlas / DataPrism 调用云端模型时，会把相关内容（文本、检索片段、表结构+少量样例）发送给你配置的模型服务商；敏感资料请先脱敏或改用本地模型。
- 模型 API Key 存在浏览器 localStorage 并随请求发给本机后端；后端不落盘、不写日志。也可以用环境变量代替。
- 所有模型输出都只用于展示/计划，不会作为代码执行；DataPrism 计划语法在服务端白名单校验。
- 这套工具是办公助手，不替代人做法律、财务或对外承诺；对外交付前请复核数字、引用和文字。

## 已知边界 / 下一步

- SlideLoom 的 PPTX 用 python-pptx 生成，已通过结构/尺寸/文本/备注验证；未在真实 PowerPoint 里逐台测试不同字体与 Office 版本的渲染差异。字体缺失时会由 Office 自动回退。
- DocAtlas 的检索是 BM25（不是向量检索）。同义改写较强的问题可能需要配置模型做综合，或后续加 embedding；扫描件 PDF 暂不 OCR。
- DataPrism 只读取 XLSX 第一个工作表；自然语言分析仅覆盖白名单里的聚合/分组/筛选/时间粒度，不做预测、因果推断或任意公式。日期自动识别是启发式，复杂格式可先清理列。
- 单用户本地应用：没有多用户权限、审计、并发编辑、云同步。
- 模型质量取决于你配置的模型和提示词；本工具的测试覆盖本地逻辑，不保证任意第三方模型稳定输出合法 JSON（有校验与回退）。

MIT 许可。欢迎提 issue、PR 或分享你的使用场景。
