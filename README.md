# 拾程 Tripick

一句话输入旅行需求 → 多节点 Agent 抽条件 / 追问 / 检索 / 核实 / 选点 / 排程 / 输出。
Python 3 · LangGraph · Streamlit 测试页 · 全离线 mock 测试。

## 流程架构

```
用户输入
  └─ route_entry ──(已有结果)──► feedback ──不满意──► select（最多 2 轮）
       │                                    └──换城市──► parse
       └─(新一轮)─► parse ──缺 5 项──► clarify（interrupt 追问，≤ 2 轮）──► parse
                      │条件齐
                      ▼
                 kb_match ─► research（收录城市：知识库景点补证据 / 未收录：博查搜 → ev_ 证据）─► poi_verify（腾讯核实）
                      ▼
                   select（LLM 选点，带反馈）─► solve（腾讯路线矩阵 + 排程，不可行回 select ≤ 2 次）
                      ▼
                   compose（天气/预算/回复）─► END
```

| 节点 | 职责 | 主要产出 |
|---|---|---|
| parse | LLM 抽取 5 项必填条件，合并上一轮约束 | constraints / missing / assumptions |
| clarify | 缺项时固定问句中断追问，最多 2 轮 | 追问载荷 |
| kb_match | 节假日 + 城市词条匹配；读取城市景点库（收录 / 参考示例） | kb |
| research | 收录城市：知识库景点按名补证据；未收录：博查搜索 + LLM 抽候选（知识库当示例）；住宿另路 | evidence / candidates / lodgings |
| poi_verify | 腾讯 POI 核实经纬度，名称打分过滤误匹配 | verified 候选 |
| select | LLM 从候选池选点（按同行人 / 属性 / 兴趣 / 预算，防同类扎堆，带排除/反馈约束） | selected |
| solve | 路线矩阵 → 分天 → 排序 → 时间轴（午餐 11:30–13:00、晚餐 19:00–20:30 占位，带娃/带爸妈不排晚上） | itinerary / diagnostics |
| compose | 天气、预算、回复、引用、提醒 | reply / budget / warnings |
| feedback | 判断不满意 / 换城市 / 更新条件 | 路由回 select 或 parse |

**行程路线规则**：单天 = 第一个景点 → 最后一个景点；多天 = 第 1 天先去景点、晚上到住宿，中间天从住宿出发并回住宿，最后一天从住宿出发、到最后一个景点结束（住宿取已核实推荐里离景点群较近的一家）。每天 09:30 开始；午餐 11:30–13:00、晚餐 19:00–20:30 占位（遇到暂停、饭后续剩余）；最晚 23:00 结束；带娃 / 带爸妈不排晚上（景点须 19:00 前结束）。选点：一个人每天 4 个，带娃 / 带爸妈 2 个，其余 3 个。

## 目录结构

```
app/agent/      LangGraph 编排、提示词加载、约束清洗、检索、选点、节点（nodes.py）
app/providers/  博查网页搜索、腾讯地图 POI/路线规划、Open-Meteo 天气
app/solver/     路线矩阵（SQLite 缓存 7 天）、分天、排序、时间轴（含餐占位）
app/services/   预算估算
app/knowledge/  节假日 / 城市词条 / 城市景点库加载与匹配
knowledge/      holidays.json（2026/2027）、city_terms.json（5 城 × 30 词条）、city_spots.json（30 城 × 15 景点 = 450 条）
scripts/        parse → research → select → route → compose 分步脚本 + kb_demo
streamlit_app.py 测试页（分阶段进度、追问、知识库/诊断提示、每天一个 tab、天气/预算/引用）
docs/           prompts.md（7 段提示词 + 字段约定 + 校验规格）、详细设计.html、主流程图.html、流程测试用例 xlsx（108 条）、拾程_功能与边界测试用例.xlsx（47 条）
tests/          pytest 离线测试（140 条，全 mock）
```

## 快速开始

需要 Python 3.11+（开发环境 3.13，Windows）。

```powershell
# 1) 安装依赖（建议新建虚拟环境）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

# 2) 配置环境变量：复制 .env.example 为 .env，填入自己的 key
Copy-Item .env.example .env
# .env 需要：ZHIPU_API_KEY / ZHIPU_MODEL / ZHIPU_BASE_URL / TENCENT_MAP_KEY / BOCHA_API_KEY

# 3) 运行测试页（浏览器打开 http://localhost:8501）
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py

# 4) 离线测试（全 mock，不消耗额度、不需要外网）
.\.venv\Scripts\python.exe -m pytest -q
```

> 说明：真实行程流程需要联网并配置 `.env`（智谱模型、博查搜索、腾讯地图）；离线测试全部 mock。`data/`、`.env`、`.venv/`、`.idea/` 均为本地文件，不进入版本库。

分步调试（需要联网与 .env）：`scripts/flow_parse.py` → `flow_research.py` → `flow_select.py` → `flow_route.py` → `flow_compose.py`。

## 数据源与降级

- 博查网页搜索：返回证据 `ev_编号`（标题/链接/摘要/发布时间），无链接的条目丢弃；全部失败时报错并区分额度与网络。有收录的城市：知识库 15 个景点全量按名补证据（每景 top-2，标题/摘要含全名 / 别名 / 简称才收，搜不到就剔除该景点），不做人群粗筛。未收录城市：检索词固定 4 条骨架（必去景点 / 热门景点 排名 / 景点推荐+兴趣 / 多日行程攻略）+ 必去 / 词条 / 假期，最多 7 条；证据上限 21；抽取提示词要求“尽量抽全 + 优先代表性”。
- 腾讯位置服务：POI 搜索核实经纬度（景点最多 15 个、住宿 5 个；匹配支持简称与别名），路线规划 `transit` 优先地铁。
- 路线矩阵失败时降级为直线估算并标「估算」；7 天 SQLite 缓存（`data/route_cache.sqlite`）。
- 天气（Open-Meteo，免 key）只做提醒，不参与选点与排程。
- 门票 / 住宿费用未核实，`amount=null` 并标注「未核实」；预算只把餐饮（120 元/人/天）和交通（5 元/人次，含回程）计入数字。

## 文档与测试

- 提示词与字段约定：`docs/prompts.md`（代码按标题正则加载，唯一维护源）
- 流程测试用例：`docs/拾程_LangGraph流程测试用例.xlsx`（108 条）
- 离线测试：`tests/`（140 条，mock 掉所有外部接口与 LLM）

## 已知限制

- 网页搜索走博查（`BOCHA_API_KEY`）；额度用完或请求失败时报 `search_failed` 并区分额度 / 网络。
- 知识库是 JSON 关键词 / 属性匹配（节假日 + 城市词条 + 城市景点库），不是向量检索；城市景点库已收录 30 城 × 15 个景点（`knowledge/city_spots.json`，字段由《旅游知识库.docx》规则整理为 name / aliases / category / activities / tags / best_for）。
- `docs/prompts.md` 中的 AGENT_SYSTEM / EXPLAIN_DAY 提示词尚未接入节点；9 个工具与 explain_day 未实现。
- 前端仅 Streamlit 测试页；FastAPI / Vue 未做。
- 短期记忆仅保存在当前页面会话（刷新即清空），不落盘。
