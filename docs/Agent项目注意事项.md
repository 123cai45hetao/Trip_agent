# Agent 项目注意事项（拾程 Tripick 真实踩坑清单）

> 按主题整理本项目实际踩过的坑与结论，做下一个类似项目时先过一遍。
> 每条尽量写成「现象 → 原因 → 做法」。

## 1. 状态、编排与任务

- **State 字段要一次想全，后续只增不删**：`constraints / evidence / candidates / selected / itinerary / budget / warnings / error / stage / locks / manual_costs`。遗留字段乱改会让前端快照和 checkpoint 一起崩。
- **新请求要重置上一轮残留**：`node_parse` 里必须清 `locks / manual_costs / excluded_pois`，否则重新规划还带着上次的锁与手填预算（踩过，D2 才修）。
- **`stage` 是进度来源**：每节点返回 `stage`，任务表随流更新；前端把 stage 翻成人话。任务表 `stage` 只是近似值——节点执行中显示的是上一个已完成节点，所以「parse 很慢」往往其实卡在 research。
- **所有循环必须有上限**：clarify ≤2 轮、solve 不可行回 select ≤2 次、LLM 选点校验重试 ≤1 次。没有上限的环在线上一定会咬人。
- **编辑写回 checkpoint**：`graph.update_state(cfg, values, as_node="compose")`——`as_node` 必须是终节点，否则会残留待执行节点/next。不要把编辑做成一次完整 graph 重跑。
- **节点完成后才更新阶段**：长时间节点（例如 research/select）期间任务 stage 不变，看门狗时间要按「整单」算，不是按节点算。

## 2. LLM 与提示词

- **提示词唯一维护源**：`docs/prompts.md`，代码按标题加载；改 prompt 与 `build_prompt` 占位符必须同步（新增 `$locks_json` 时两边一起改，否则 `Template.substitute` 直接报 KeyError）。
- **结构化输出严格校验**：模型输出 JSON 后必须校验数量、id 在候选池、必去点、重复、理由长度/数字来源；失败重试一次，仍失败走规则兜底（`fallback_selection`），不要让 LLM 失败=整单失败。
- **LLM 很慢且抖动大**：本项目单次调用超时 120s；实测 select 阶段 43s 与 89.5s 都可能出现（同一天同一请求）。**不要用超长超时掩盖慢**——把慢阶段拆开、能降级的降级、能少的调用少。
- **总耗时预算**：看门狗 240s（前端多等 10s 到 250s）。冷缓存 + 并发 + LLM 抖动会轻易顶到 235s；一单里 research 60–101s、select 43–90s 是大头。并发 worker 默认 2：同时来两单会互相拖慢，别指望 2 并发 = 2 倍吞吐。
- **超时文案要明确**：`这次处理超过 4 分钟还没完成，先停下来了，请稍后重试。`——把错误码和原始异常吞掉，只给可行动的提示。
- **不要编造**：候选、价格、时间、评价，没有来源就标「未核实」/不写；LLM 选点的理由只能引用输入里有的信息（校验会卡数字来源）。
- **别让模型输出写成"用户选择了"**：推断与事实分开，提示词里明确约束。

## 3. 外部数据、证据与配额

- **先核实再入行程**：伪景点/错别字地点不能进池；腾讯地点搜索核实 + 名称打分，查不到就剔；全查不到时区分「额度用完 / 频控 / 服务不可用 / 确实不存在」四种文案。
- **搜索必须过分量门槛**：无链接丢弃；标题/摘要必须含景点全名/别名才收；每景 top-2；总证据上限 30。
- **配额是共享且按 key 的**：腾讯地点搜索、路线规划都吃同一个 `TENCENT_MAP_KEY` 的当日配额（121=当日上限）。额度用完时：
  - 景点全挂 → 整单失败并明确提示明天再试；
  - 部分挂 → 用缓存/已核实结果继续，并在 warnings 里写清楚「部分没核实完」。
  - 缓存能兜一部分，但不能假装全核实。
- **搜索缓存**：正常结果 7 天、空结果只 1 小时；**异常不缓存**（别把一次网络抖动锁 7 天）；提供 `TRIPICK_SEARCH_CACHE=off` 便于评测。
- **路线/几何分开缓存**：矩阵（时长/km）与折线（geometry）分开；编辑只重算变动的段；估算段被缓存在 `route_cache`（6h）会让地图整份降级，偶发「没有真实地图」的元凶——地图规则是「所有地点与每一段都是腾讯实测」才 ready，任一段估算/缺折线就整份 unavailable。
- **>25km** 直接走估算；3km 以上不走步行兜底；这些阈值要在文档与评测里有数。
- **速率/并发**：证据检索并发 3（`TRIPICK_SEARCH_WORKERS`）；地图矩阵逐点有 deadline。别为了快把第三方打到限流。

## 4. 密钥与隐私

- **两种腾讯 key 绝不混用**：
  - `TENCENT_MAP_KEY` = WebService（地点搜索/路线），只留后端，**绝不能下发浏览器**；
  - `TENCENT_MAP_JS_KEY` / `VITE_TENCENT_MAP_KEY` = JavaScript API GL（浏览器底图），通过 `GET /api/config` 运行期下发，必须配域名白名单。
  - 曾经把 JS key 填进 `TENCENT_MAP_KEY`、把 WebService key 填进 JS key 两次踩坑；控制台配额也是按 key+服务分开的。
- **`.env` / `.env.local` 不进仓库**：`.gitignore` 写好；提交前扫 diff（`sk-`、`oauth2:`、长 token 模式）；日志/报错不打印密钥值；文档里只写指纹（前4后4）不写明文。
- **前端只调公开接口**：`/api/threads/...`、`/api/jobs/...`、`/api/config`、`/healthz`；不直连模型/搜索/地图 WebService。
- **分享快照白名单**：单独序列化公开字段，`ShareSnapshot` 写版本号（升版本自动作废旧缓存）；住宿名/地址、预算、聊天记录、检索词、kb、错误码都不进；地图去留按需求改版本号重做。
- **`thread_id` 不是安全凭据**：无登录鉴权时不要录真实隐私信息。

## 5. 缓存与数据持久化

- **容器重建会清空数据**：魔搭创空间容器文件不持久，SQLite 会话/分享在重新部署后清零是正常现象（提前接受，不要拿它当长期存储）。
- **不要把 SQLite 放 `/mnt/workspace`**：实测会报 `sqlite3.DatabaseError: file is not a database`；保持默认 `/app/data/tripick.db`。
- **SQLite 表结构变更要迁移**：例如 jobs 加 `kind` / `timings_json` 列，`PRAGMA table_info` 检查 + `ALTER TABLE ADD COLUMN` 自动补，别假设线上库是新的。
- **缓存文件放 `data/`**（gitignore），不要放包内相对路径导致只读文件系统挂。

## 6. 前端与交互

- **轮询而不是长请求**：提交 202 → 每 1s 查 job；350ms 编辑轮询 90s 超时；页面切后台/卸载要停轮询。
- **幂等 `client_msg_id`**：网络错误重试复用同一 id；同一线程已有 pending/running 返回 409（「上一条还在处理」），不要 UI 上重复创建 job。
- **取消是协作式**：`POST /threads/{id}/cancel`，pending 立即 cancelled；running 在节点边界检查取消；前端 `restart()` 先 cancel 再走。
- **刷新可恢复**：本地存 `threadId + messages`，打开时 `GET /api/threads/{id}` 看 latest；failed/timeout 要能回到输入框重发。
- **接口错误统一翻译**：`http.ts` 把 404/409/422/timeout/network 都变成中文人话；`AbortController` 区分取消与超时。
- **测试用假时间会露馅**：不要写 `not.toContain('66')` 这种会被 `Date.now()` 命中的断言；断言具体字段。
- **设计/文案**：
  - 移动端单独做减法（隐藏次要按钮/浮层/日出日落/说明行、地图 210–270px、按天横滑、单行头部）；桌面和手机视觉密度不同，不能直接等比缩放。
  - 文案「说人话」：不显示 stage/错误码/原始 JSON/百分比；操作完成靠界面反馈（不弹「已记录…」）；不写产品介绍小作文。
  - 删文案要连容器和样式一起删，不要留下空盒子（曾出现只删文字、容器还在的问题）。
  - 视觉 token 统一改 `tokens.css`；批量暖色改冷色时注意 danger 红与 warning/餐食沙金不要被一起换掉（按色相/亮度分类，改完逐屏截图核对）。

## 7. 部署（魔搭 / 同类平台）

- **只推送不会自动上线**：`git push` 到创空间仓库后需要调 `POST /openapi/v1/studios/<user>/<name>/deploy`（Bearer 访问令牌）或页面点「上线」；轮询状态到 `Running` 再验收。
- **访问令牌可能多个/过期**：旧令牌会 401；不要把令牌写进仓库或脚本文件，命令走后临时注入环境变量/内联。
- **脚本访问带浏览器 UA**：无 UA 的 curl 可能被网关 403；本地/在线验证都带上 `User-Agent`。
- **上线后验真**：`/healthz`、`/api/config`（JS key 是否下发但不泄露后端 key）、`/openapi.json` 路径数、首页 HTML 引用的新 JS 分包里是否有新文案；不要只看 Running。
- **免费实例限制**：2 vCPU / 8GB、会休眠；并发 worker 2；不要在部署机做重计算（例如地图截图）；容器重建会清会话。
- **本地与线上 key 同步**：本地 `.env` 改了 key、线上后台没改 → 线上仍 121；改后台环境变量后必须重新点「上线」才生效。

## 8. 测试与工程纪律

- **全离线 mock**：pytest 不碰真实 LLM/搜索/地图；前端 Vitest 不依赖网络；边界用 fake SDK/假 fetcher。
- **覆盖真实发生的 Bug**：锁点在「删点→太赶重选」后跑错天、`no_evening` 与住宿锚点冲突导致晚餐排在回住宿后面、新增列未迁移、编辑后住宿锚点找不到（compose 裁掉坐标）——每条都补了单测。
- **测试数字别写死在文档忘了改**：README / docs/README 的 300 / 124 要随测试变化同步（已经踩过 129 vs 124 不同步）。
- **flaky 测试要改断言根因**，不要靠重跑碰运气。
- **提交前**：`git status`、`git diff --stat`、隐私扫描、全量 pytest + vitest + typecheck + build；改动大时再手工跑一次接口冒烟。
- **协作纪律（对 AI / 协作者都适用）**：
  - 先设计 → 确认 → 改代码；需求方没确认不动手（评审意见/材料 ≠ 执行指令）。
  - 优化类改动先记基线 → 改 → 同条件对比，给出数据。
  - 不擅自 commit/push；上线要明确授权；密钥只经平台后台。
  - 术语用人话解释；做完主动报改动、验证结果与遗留风险。

## 9. 收尾检查清单

- [ ] GitHub main、魔搭 master 与线上版本三者一致；`/healthz` 正常
- [ ] README / docs 索引 / 交接说明里的接口、测试数字、视觉规范是最新的
- [ ] 首页截图更新为当前 UI；旧版截图/临时素材已替换
- [ ] 需求验收表逐条有结论（通过 / 不做及原因）
- [ ] 无 `.env`、`.db`、构建产物进入仓库
- [ ] 临时缓存/备份/测试产物已清（保留 `data/tripick.db` 与用户资料）
