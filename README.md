# 拾程 Tripick

一句话输入旅行需求 → 多节点 Agent 抽条件 / 追问 / 检索 / 核实 / 选点 / 排程 → 带真实腾讯地图、时间轴与预算的行程。
Python 3 · LangGraph · FastAPI · SQLite · Vue 3 + 腾讯地图 JavaScript API GL · Streamlit 测试页 · 全离线 mock 测试。

**在线体验**：https://aaabc1277-tripick.ms.show （魔搭创空间 Docker 免费实例，空闲可能休眠需等待唤醒；部署说明见 `docs/部署上线.md`）

## 项目简介

拾程 Tripick 是一个“说一句话就能出可执行行程”的旅行规划助手：用户只描述想去哪、玩几天、和谁一起、预算，它先追问缺失条件，再检索并核实景点/住宿，按兴趣与同行人挑选组合，排出每天的时间轴与真实路线，并给出预算估算和脱敏分享链接。后端 Python 3 + LangGraph + FastAPI + SQLite，前端 Vue 3 + Vite + TypeScript + 腾讯地图，另有 Streamlit 对照测试页；结果页支持清单式编辑（锁定 / 删除 / 夹缝添加 / 当天移动 / 优化路线 / 手填门票与住宿总价 / 自定义酒店）。离线测试全 mock（pytest 300 条 + Vitest 124 条）。

| 首页（桌面 1440px） | 首页（手机 390px） |
|---|---|
| ![首页（桌面）](docs/screenshots/home-desktop.png) | ![首页（手机）](docs/screenshots/home-mobile.png) |


## 架构

```
Vue 3 前端（frontend/，推荐）──HTTP──┐
Streamlit 测试页（对照 / 调试）─HTTP──┴──► FastAPI 后端（app/api，任务队列 / 幂等 / 超时恢复）
                                              ├──► SQLite data/tripick.db（SqliteSaver 对话状态 + threads/jobs 任务表）
                                              └──► LangGraph（9 节点：parse → … → compose，支持 interrupt 追问与反馈重选）
```

流内链路：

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
| research | 收录城市：知识库 25 个景点按规则排序取前 15 个按名补证据；未收录：博查搜索 + LLM 抽候选（知识库当示例）；住宿另路 | evidence / candidates / lodgings |
| poi_verify | 腾讯 POI 核实经纬度，名称打分过滤误匹配 | verified 候选 |
| select | LLM 从候选池选点（按同行人 / 属性 / 兴趣 / 预算，防同类扎堆，带排除/反馈约束） | selected |
| solve | 路线矩阵 → 分天 → 排序 → 时间轴（午餐 11:30–13:00、晚餐 19:00–20:30 占位，带娃/带爸妈不排晚上）→ 定稿后补真实地图点位与路线 | itinerary（含 map） / diagnostics |
| compose | 天气、预算、回复、引用、提醒 | reply / budget / warnings |
| feedback | 判断不满意 / 换城市 / 更新条件 | 路由回 select 或 parse |

**行程路线规则**：单天 = 第一个景点 → 最后一个景点；多天 = 第 1 天先去景点、晚上到住宿，中间天从住宿出发并回住宿，最后一天从住宿出发、到最后一个景点结束（住宿取已核实推荐里离景点群较近的一家）。每天 09:30 开始；午餐 11:30–13:00、晚餐 19:00–20:30 占位（遇到暂停、饭后续剩余）；最晚 23:00 结束；带娃 / 带爸妈不排晚上（景点须 19:00 前结束）。选点：一个人每天 4 个，带娃 / 带爸妈 2 个，其余 3 个。

## 目录结构

```
app/agent/      LangGraph 编排、提示词加载、约束清洗、检索、选点、节点（nodes.py）
app/api/        FastAPI 路由 / Pydantic 模型 / 任务服务（幂等、轮询、超时、重启恢复）
app/storage/    SQLite 业务库（threads / jobs 表）
app/providers/  博查网页搜索、腾讯地图 POI/路线规划、Open-Meteo 天气
app/solver/     路线矩阵（SQLite 缓存 7 天）、分天、排序、时间轴（含餐占位）
app/services/   预算估算
app/knowledge/  节假日 / 城市词条 / 城市景点库加载与匹配
knowledge/      holidays.json（2026/2027）、city_terms.json（5 城 × 30 词条）、city_spots.json（30 城 × 15 景点 = 450 条）
scripts/        parse → research → select → route → compose 分步脚本 + kb_demo
frontend/       Vue 3 + Vite + TypeScript 正式前端（首页 / 追问 / 进度 / 结果 / 真实腾讯地图 / 脱敏分享；含 Vitest 测试）
streamlit_app.py Streamlit 测试页（HTTP 调 FastAPI；分阶段进度、追问、知识库/诊断、每天一 tab、天气/预算/引用）
docs/           prompts.md（7 段提示词 + 字段约定 + 校验规格）、前端交接说明.md、openapi.json、详细设计.html、需求与验收清单、联调/修复验收测试用例 xlsx、部署上线.md、archive/（历史测试用例归档）
tests/          pytest 离线测试（300 条，全 mock）；前端测试与依赖见 frontend/package.json
Dockerfile      生产镜像（多阶段：构建前端 → 运行 FastAPI 同源托管前端与接口，默认端口 7860 适配魔搭创空间）
requirements-streamlit.txt  可选 Streamlit 测试页依赖（后端运行不需要）
```

## 快速开始

需要 Python 3.11+（开发环境 3.13，Windows）；运行前端还需要 Node.js 20+ 与 npm。

```powershell
# 1) 安装依赖（建议新建虚拟环境）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

# 2) 配置环境变量：复制 .env.example 为 .env，填入自己的 key
Copy-Item .env.example .env
# .env 需要：ZHIPU_API_KEY / ZHIPU_MODEL / ZHIPU_BASE_URL / TENCENT_MAP_KEY / BOCHA_API_KEY
# 可选：TENCENT_MAP_JS_KEY（浏览器端 JS key，后端经 GET /api/config 下发给前端显示真实底图）

# 3) 启动后端（终端 A；接口文档 http://127.0.0.1:8000/docs，健康检查 /healthz）
.\.venv\Scripts\python.exe -m uvicorn app.api.main:app --port 8000

# 4) 启动 Vue 前端（终端 B；浏览器打开 http://localhost:5173）
cd frontend
npm install
npm run dev

# 可选：在 frontend/.env.local 配置真实地图浏览 key（留空则自动展示路线示意）
# VITE_TENCENT_MAP_KEY=你的腾讯地图 JavaScript API GL key（配置 localhost 域名白名单，不是后端 WebService key）

# 5)（可选）启动 Streamlit 测试页（终端 C；浏览器打开 http://localhost:8501）
cd ..
.\.venv\Scripts\python.exe -m pip install -r requirements-streamlit.txt
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py

# 6) 离线测试（全 mock，不消耗额度、不需要外网）
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm test
```

> 说明：真实行程流程需要联网并配置 `.env`（智谱模型、博查搜索、腾讯地图 WebService）；离线测试全部 mock。浏览器底图用腾讯地图 JavaScript API GL 的 **浏览器端 key**：线上由后端环境变量 `TENCENT_MAP_JS_KEY` 经 `GET /api/config` 运行期下发（必须配域名白名单；绝不要用或泄露后端 `TENCENT_MAP_KEY`），本地开发也可用前端 `VITE_TENCENT_MAP_KEY`。两者都没有、旧行程没有地图数据或 SDK 加载失败时，前端自动回退到明确标注的路线示意。
> `data/`（含 `tripick.db` 与路线缓存）、`.env`、`.env.local`、`.venv/`、`.idea/`、`frontend/node_modules/` 与构建产物均为本地文件，不进入版本库。
> 可选后端环境变量：`TRIPICK_DB_PATH`（数据库路径，默认 `data/tripick.db`）；`TENCENT_MAP_JS_KEY`（浏览器端地图 key，经 `/api/config` 下发）；`TRIPICK_SEARCH_CACHE=off` 关闭检索缓存（博查/腾讯地点 7 天缓存，默认开启）；`TRIPICK_SEARCH_WORKERS`（景点证据并发数，默认 3）；Streamlit 测试页可用 `TRIPICK_API_URL`（默认 `http://127.0.0.1:8000`）。前端环境变量与代理见 `frontend/README.md`。

## 后端接口与防脆

| 接口 | 作用 |
|---|---|
| `POST /api/threads/{thread_id}/messages` `{message, client_msg_id}` | 提交一句话（需求 / 追问回答 / 反馈）→ **202** `{job_id, thread_id, status}` |
| `GET /api/jobs/{job_id}` | 查任务状态：`status`（pending / running / done / failed / waiting_clarify）、`stage`、`clarify`、`result`、`error` |
| `GET /api/threads/{thread_id}` | 恢复会话：最近 job 列表 + 最新完整结果 |
| `POST /api/threads/{thread_id}/cancel` | 取消该会话排队/运行中的任务（返回 `{ok, cancelled, cancelling}`） |
| `GET /api/config` | 下发浏览器端地图 JS key（`{map_key}`，绝不返回后端密钥） |
| `POST /api/threads/{thread_id}/edits` `{client_msg_id, op, ...}` | 结果页清单式编辑（`lock/unlock/remove/add/move/optimize_day/set_cost/set_hotel`；走 job 队列、**不调 LLM**、幂等）→ **202** `{job_id, thread_id, status}` |
| `GET /api/threads/{thread_id}/edit-options` | 结果页可添加候选（已核实、未入选、未排除，最多 15 个）+ 当前锁定列表 + 手填预算 |
| `GET /healthz` | 健康检查 |

- **不干等**：一次行程要几十秒到几分钟；提交立即返回 `job_id`，Vue 前端约每 1 秒轮询，Streamlit 测试页每 0.4 秒轮询，显示已完成阶段、下一步与已用秒数。
- **防重复点击**：`(thread_id, client_msg_id)` 唯一约束，重复提交返回同一个 `job_id`；同一会话已有运行中任务返回 **409**。
- **防卡死**：任务级 240 秒看门狗标 `timeout`；服务启动把所有残留 pending/running 标 `interrupted`；未捕获异常统一返回脱敏提示，不暴露堆栈。
- **持久化**：LangGraph `SqliteSaver` 保存对话与追问中断状态，`jobs` 表保存任务结果快照；服务重启后等待追问的会话仍可继续回答。
- **边界**：单进程 uvicorn + 线程池（默认 2），不做登录/多副本；已部署到魔搭创空间免费演示实例（`thread_id` 由前端 UUID 生成）。

分步调试（直连图，需要联网与 .env）：`scripts/flow_parse.py` → `flow_research.py` → `flow_select.py` → `flow_route.py` → `flow_compose.py`。

## 数据源与降级

- 博查网页搜索：返回证据 `ev_编号`（标题/链接/摘要/发布时间），无链接的条目丢弃；全部失败时报错并区分额度与网络。有收录的城市：先从知识库 25 个景点里按规则（必去 > 同行人 best_for > 兴趣 tags/类别，同分保持原顺序）排序取前 15 个，再按名补证据（每景 top-2，标题/摘要含全名 / 别名 / 简称才收，搜不到就剔除该景点）；`TRIPICK_SPOT_RANK=off` 可退回原顺序取前 15。未收录城市：检索词固定 4 条骨架（必去景点 / 热门景点 排名 / 景点推荐+兴趣 / 多日行程攻略）+ 必去 / 词条 / 假期，最多 7 条；证据上限 21；抽取提示词要求“尽量抽全 + 优先代表性”。
- 腾讯位置服务：POI 搜索核实经纬度（景点最多 15 个、住宿 5 个；匹配支持简称与别名），路线规划 `transit` 优先地铁。定稿后后端把本次排程实际使用的地点坐标（GCJ-02）与逐段真实折线写入 `itinerary.map`；只有地点和路线都来自腾讯才为 `ready`，否则 `unavailable`，由前端明确降级为路线示意。前端只展示后端定稿数据，不在浏览器另算路。
- 路线矩阵失败时降级为直线估算并标「估算」；7 天 SQLite 缓存（`data/route_cache.sqlite`，与业务库分开）。
- 天气（Open-Meteo，免 key）只做提醒，不参与选点与排程。
- 门票 / 住宿费用未核实时 `amount=null` 并标注「未核实」；结果页清单编辑里用户手填的门票（按景点）与住宿总价（一次付清，不乘晚数）按填写金额计入估算，备注「您已填写的」；餐饮（120 元/人/天）和交通（5 元/人次，含回程）仍按固定标准估算。
- 结果页清单编辑只重算被改的那一天：按用户摆的顺序连线（`build_day(fixed_order=True)`），不自动重排；每天一个「优化路线」按钮才调用算法重排当天；编辑不套 19:00 截断/23:00 诊断，餐食只作途中占位。锁定点不能删、不能移走，后续「换一批 / 太赶」会保留并放回锁定天。

## 文档与测试

- 文档导航：`docs/README.md`（按设计 / 测试 / 部署 / 截图分类的索引）
- 提示词与字段约定：`docs/prompts.md`（代码按标题正则加载，唯一维护源）
- 详细设计：`docs/详细设计.html`（v0.19，含第 15 节后端与持久化）
- 前端交接资料：`docs/前端交接说明.md`（第 9 节为真实腾讯地图增补）、`docs/openapi.json`（接口契约、状态机、字段、视觉与验收清单）
- 前端说明：`frontend/README.md`（启动、环境变量、真实地图和降级边界、测试）
- 需求与验收：`docs/项目需求与验收清单.md`（31 条，REQ-A1–H3）；联调测试用例：`docs/拾程_前后端联调测试用例.xlsx`（44 条 + 边界值矩阵 16 项 + 执行统计 + 缺陷记录）
- 本轮修复验收：`docs/拾程_修复验收测试用例.xlsx`（42 条，对应本轮问题 #1–#7、#9 + 边界值矩阵 18 项 + 执行统计 + 缺陷记录）
- P6 清单式编辑手测：`docs/P6_清单式编辑_测试用例.xlsx`（43 条：界面/锁定/删除/添加/移动/优化/手填预算/自定义酒店/系统分享 + 执行统计 + 缺陷记录）
- 归档测试用例：`docs/archive/`（早期 LangGraph 流程 108 条、功能与边界 47 条，已被需求验收清单与前后端联调用例取代）
- 部署上线：`docs/部署上线.md`（魔搭 ModelScope Docker 创空间：创建、推送、环境变量、`/mnt/workspace` 数据库坑、更新与限制）
- **UI 常用设计稿**：`docs/UI常用设计稿.html`（v0.5 色板 / 字体 / 组件 / 移动端适配，可复用到其它项目）
- **Agent 项目实践路线**：`docs/Agent项目实践路线.md`（从选题到部署的 10 个阶段，做下一个 Agent 项目按它走）
- **Agent 项目注意事项**：`docs/Agent项目注意事项.md`（本项目的真实踩坑清单：模型、外部服务、部署、前端、协作）
- 离线测试：`tests/`（300 条，mock 掉所有外部接口与 LLM）；`frontend/src/**/*.spec.ts`（Vitest 124 条，前端状态机、组件与结果页编辑接线测试）

## 已知限制

- 网页搜索走博查（`BOCHA_API_KEY`）；额度用完或请求失败时报 `search_failed` 并区分额度 / 网络。
- 知识库是 JSON 关键词 / 属性匹配（节假日 + 城市词条 + 城市景点库），不是向量检索；城市景点库已收录 30 城、共 750 个景点（`knowledge/city_spots.json`，每城 25 个；字段为 name / aliases / category / activities / tags / best_for；仍可继续扩到每城 40 个）。新增景点均经同程程心核实，同程未收录的再用腾讯地点搜索兜底。
- `docs/prompts.md` 中的 AGENT_SYSTEM / EXPLAIN_DAY 提示词尚未接入节点；9 个工具与 explain_day 未实现。
- 地图底图依赖腾讯地图 JavaScript API GL 的合法浏览器 key 与域名白名单；后端 WebService key 的 POI 配额耗尽时，行程仍可能生成但地图降级为示意。没有真实 key 的自动化验证使用 fake SDK，不等于线上底图验收。
- 已部署为魔搭创空间免费演示实例（空闲可能休眠、容器重建会清空 SQLite 会话）；线上地图底图由环境变量 `TENCENT_MAP_JS_KEY` 经 `GET /api/config` 运行期下发，缺 key 或 SDK 加载失败时降级为明确标注的路线示意；无登录鉴权、无多副本；会话结果按 `thread_id` 隔离，请勿把 `thread_id` 当作安全凭据。
- 视觉规范（2026-12-29 起 v0.5）：海盐蓝 `#4A6ED2` 主色 + 晴空蓝 `#52A5E8` 辅色 + 鸢尾紫/沙金点缀 + 冷雾白底；完整色板、组件与移动端规则见 `docs/UI常用设计稿.html`。
