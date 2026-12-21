"""拾程 Tripick · LangGraph 流程测试页（Streamlit）。

运行（项目根目录）：
    .\\.venv\\Scripts\\python.exe -m streamlit run streamlit_app.py
"""
from __future__ import annotations

import uuid

import streamlit as st
from langgraph.types import Command

from app.agent.graph import new_memory_graph

st.set_page_config(page_title="拾程 Tripick · 流程测试", layout="wide")

st.markdown("""
<style>
.stApp { background-color: #F5F7FA; }
.block-container { padding-top: 1.6rem; padding-bottom: 5rem; max-width: 1100px; }
h1, h2, h3 { color: #1F2933; }
</style>
""", unsafe_allow_html=True)


# 每个页面会话一份图（含 MemorySaver 短期记忆）：随会话创建，刷新/关闭页面即释放，不跨会话共享
if "graph" not in st.session_state:
    st.session_state["graph"] = new_memory_graph()
graph = st.session_state["graph"]

if "sid" not in st.session_state:
    st.session_state["sid"] = uuid.uuid4().hex
if "chat" not in st.session_state:
    st.session_state["chat"] = []
if "pending" not in st.session_state:
    st.session_state["pending"] = None
if "final_state" not in st.session_state:
    st.session_state["final_state"] = None
if "started" not in st.session_state:
    st.session_state["started"] = False


def _config() -> dict:
    return {"configurable": {"thread_id": st.session_state["sid"]}}


NODE_LABELS = {
    "parse": "理解需求、抽取条件",
    "clarify": "整理要跟你确认的问题",
    "kb_match": "匹配城市知识库与假期",
    "research": "补证据并整理候选景点",
    "poi_verify": "核实景点和住宿真实性",
    "select": "挑选景点并写推荐理由",
    "solve": "排每天的先后顺序与时间轴",
    "compose": "查天气、算预算、写总结",
    "feedback": "理解你的调整意见",
}
NEXT_HINT = {
    "parse": "检查条件是否齐全",
    "kb_match": "检索或按景点名补证据",
    "research": "核实景点和住宿真实性",
    "poi_verify": "挑选景点并写推荐理由",
    "select": "排每天的先后顺序与时间轴",
    "solve": "查天气、算预算、写总结",
    "feedback": "准备重新选点",
}


def _stream_run(graph_input, cfg) -> tuple[dict | None, dict | None]:
    """分阶段跑图，边跑边把已完成步骤刷到页面上；返回 (追问载荷, 最终状态)。"""
    progress = st.empty()
    done_labels: list[str] = []

    def paint(active: str) -> None:
        lines = ["**正在为你排行程，请稍候…**", ""]
        for label in done_labels:
            lines.append(f"- ✅ {label}")
        if active:
            lines.append(f"- ⏳ {active}")
        progress.markdown("\n".join(lines))

    paint("理解你的需求")
    interrupted = None
    try:
        for chunk in graph.stream(graph_input, config=cfg, stream_mode="updates"):
            if "__interrupt__" in chunk:
                interrupted = chunk["__interrupt__"]
                paint("等您补充信息")
                continue
            for node in chunk:
                label = NODE_LABELS.get(node, node)
                if label not in done_labels:
                    done_labels.append(label)
                paint(NEXT_HINT.get(node, "继续处理"))
    finally:
        progress.empty()
    if interrupted:
        first = interrupted[0]
        return getattr(first, "value", first), None
    state_obj = graph.get_state(cfg)
    return None, dict(state_obj.values) if state_obj and state_obj.values else {}


def reset_chat() -> None:
    st.session_state["sid"] = uuid.uuid4().hex
    st.session_state["chat"] = []
    st.session_state["pending"] = None
    st.session_state["final_state"] = None
    st.session_state["started"] = False
    st.session_state["graph"] = new_memory_graph()


with st.sidebar:
    st.markdown("### 拾程 · 测试面板")
    if st.button("重新开始", use_container_width=True):
        reset_chat()
        st.rerun()
    st.caption("短期记忆只保存在当前页面会话：刷新或关闭页面就清空，不记录历史对话。")
    st.divider()
    st.markdown("**流程**")
    st.markdown("抽条件 → 缺项追问 → 知识库匹配 → 检索/补证据 → 地点核实 → 选点 → 排程 → 输出")
    st.caption("结果页下方输入一句话就是“不满意反馈”，会回选点重新生成（最多 2 次）。")

st.markdown("""
<div style="padding: 6px 0 18px 0;">
  <div style="font-size: 13px; letter-spacing: 2px; color: #3FA9F5;">拾程 TRIPICK · LANGGRAPH 流程测试</div>
  <h1 style="margin: 6px 0 4px 0; font-size: 38px; font-weight: 800; letter-spacing: -0.01em; color: #1F2933;">
    一句话，<span style="background: linear-gradient(transparent 62%, #FFD9C4 62%);">排出一条能走的行程。</span>
  </h1>
  <div style="color: #8A939E; font-size: 14px;">
    知识库匹配 → 检索/补证据 → 地点核实 → 选点 → 排程 → 天气与预算
  </div>
</div>
""", unsafe_allow_html=True)


def render_final(state: dict) -> None:
    reply = (state.get("reply") or "").strip()
    if reply:
        with st.chat_message("assistant"):
            st.markdown(f"**{reply}**")
    if state.get("notice"):
        st.warning(state["notice"])

    diagnostics = state.get("diagnostics") or {}
    if diagnostics:
        st.warning("排程校验没通过：" + (diagnostics.get("message") or "这版排不下"))
        for tip in diagnostics.get("suggestions") or []:
            st.markdown(f"- {tip}")

    itinerary = state.get("itinerary")
    kb = state.get("kb") or {}
    matched = kb.get("matched_terms") or []
    kb_bits = []
    spots = kb.get("spots") or []
    examples = kb.get("examples") or {}
    city_txt = kb.get("city") or ""
    if spots:
        sample = "、".join(str(s.get("name") or "") for s in spots[:4] if s.get("name"))
        kb_bits.append(f"知识库已收录{city_txt}：{len(spots)} 个景点（{sample} 等）")
    elif examples:
        kb_bits.append(f"知识库未收录{city_txt}：检索时参考 {examples.get('reference_city')} 的 "
                       f"{len(examples.get('spots') or [])} 个景点示例")
    if matched:
        kb_bits.append("命中词条：" + "、".join(f"{t['term']}（{t['category']}）" for t in matched))
    if kb_bits:
        st.caption("　｜　".join(kb_bits))

    if itinerary and itinerary.get("days"):
        weather_by_date = state.get("weather") or {}
        days = itinerary["days"]
        tabs = st.tabs([f"第 {d['day']} 天" for d in days])
        for tab, d in zip(tabs, days):
            with tab:
                head = f"**{d.get('date') or '日期未定'}**"
                w = weather_by_date.get(d.get("date")) or {}
                if w:
                    head += (f"　{w.get('text')} {w.get('temp_min')}–{w.get('temp_max')}°C"
                             f"　降水 {w.get('rain_prob')}%　日落 {w.get('sunset')}")
                st.markdown(head)
                anchor = d.get("start_anchor") or {}
                if anchor.get("name"):
                    st.caption(f"🏨 从住宿出发：{anchor.get('name')}（{anchor.get('address') or '地址未核实'}）")
                first_spot = True
                for it in d.get("items") or []:
                    kind = it.get("kind", "spot")
                    if kind in ("lunch", "dinner"):
                        st.caption(f"🍚 {it['name']} {it['arrive']}–{it['leave']}")
                        continue
                    if it.get("segment") == "continue":
                        st.markdown(f"**{it['arrive']}–{it['leave']}　{it['name']}（续）**"
                                    f"（再停留 {it['stay_min']} 分钟）")
                        continue
                    with st.container(border=True):
                        st.markdown(f"**{it['arrive']}–{it['leave']}　{it['name']}**"
                                    f"（停留 {it['stay_min']} 分钟）")
                        if it.get("travel_mode"):
                            label = "从住宿过来" if first_spot else "上一站过来"
                            st.caption(f"{label}：{it['travel_mode']} 约 {it['travel_min']} 分钟"
                                       f" / {it['travel_km']} km")
                        st.write(f"理由：{it.get('reason') or '—'}　"
                                 f"出处：{'、'.join(it.get('evidence_ids') or [])}")
                    first_spot = False
                if d.get("unplaced"):
                    st.caption("未排进 19:00 前：" + "、".join(d["unplaced"]))
                ret = d.get("return_leg") or {}
                end_anchor = d.get("end_anchor") or {}
                if ret and end_anchor.get("name"):
                    ret_label = "前往住宿" if not d.get("start_anchor") else "回住宿"
                    st.caption(f"🏨 {ret_label}：{end_anchor.get('name')} · {ret.get('mode')} 约 "
                               f"{ret.get('travel_min')} 分钟 / {ret.get('travel_km')} km，约 {ret.get('arrive')} 到")
                st.caption(f"当天路上约 {d.get('total_travel_min')} 分钟 / {d.get('total_km')} km")
        totals = itinerary.get("totals") or {}
        st.caption(f"合计 {totals.get('spot_count')} 个景点，路上约 {totals.get('total_travel_min')} 分钟，"
                   f"直线约 {totals.get('total_km')} km")

    budget = state.get("budget")
    if budget:
        st.markdown("#### 预算估算")
        for item in budget.get("items") or []:
            amount = "未核实" if item.get("amount") is None else f"¥{item.get('amount')}"
            st.markdown(f"- {item.get('category')}：**{amount}**　{item.get('note') or ''}")
        st.caption(f"估算合计 ¥{budget.get('estimated_total')}；"
                   f"预算 {('¥' + str(budget.get('budget_total'))) if budget.get('budget_total') is not None else '未设上限'}；"
                   f"差额 {('¥' + str(budget.get('remaining_vs_budget'))) if budget.get('remaining_vs_budget') is not None else '—'}")

    assumptions = state.get("assumptions") or []
    if assumptions:
        with st.expander(f"本次采用的假设（{len(assumptions)} 条）", expanded=False):
            for a in assumptions:
                st.markdown(f"- {a}")

    warnings = state.get("warnings") or []
    if warnings:
        with st.expander("提醒", expanded=False):
            for w in warnings:
                st.markdown(f"- {w}")

    citations = state.get("citations") or []
    if citations:
        with st.expander(f"出处引用（{len(citations)} 条）", expanded=False):
            for c in citations:
                stale = "（旧文，仅供参考）" if c.get("is_stale") else ""
                st.markdown(f"- `{c.get('ev_id')}` [{c.get('title')}]({c.get('url')})　"
                            f"{c.get('source_type')} · 发布 {c.get('publish_date') or '未知'} · "
                            f"抓取 {c.get('fetched_at')}{stale}")

    lodgings = state.get("lodgings") or []
    if lodgings:
        with st.expander(f"住宿推荐（{len(lodgings)} 条，不进路线）", expanded=False):
            for lg in lodgings:
                st.markdown(f"- **{lg.get('name')}**（{lg.get('area') or '区域未核实'}）"
                            f"参考价：{lg.get('price_range') or '未核实'}　{lg.get('address') or ''}")
                ev_ids = "、".join(lg.get("evidence_ids") or [])
                st.caption(f"poi_id：{lg.get('poi_id') or '未核实'}　出处：{ev_ids or '未核实'}")

    queries = state.get("search_queries") or []
    if queries:
        with st.expander("本次检索词", expanded=False):
            for q in queries:
                st.markdown(f"- {q}")

    if state.get("error"):
        st.caption(f"状态：{state.get('error')}")


# ---------- 历史用户消息 ----------
for role, text in st.session_state["chat"]:
    if role == "user":
        with st.chat_message("user"):
            st.markdown(text)

# ---------- 追问中 ----------
pending = st.session_state["pending"]
if pending:
    with st.chat_message("assistant"):
        st.markdown(f"还差几项，想跟您确认一下（第 {pending.get('round')}/{pending.get('max_rounds')} 轮）：")
        for q in pending.get("questions") or []:
            st.markdown(f"- {q.get('text')}")

# ---------- 最终结果 ----------
final_state = st.session_state["final_state"]
if final_state:
    render_final(final_state)

# ---------- 输入框 ----------
if pending:
    placeholder = "回答上面的问题，可以一次说完"
elif final_state and final_state.get("error"):
    placeholder = "重新输入完整需求，比如：周末去深圳，预算两千，一个人"
elif final_state:
    placeholder = "不满意？说一句让它重选（如：太赶了 / 不想去某地 / 换一批）"
else:
    placeholder = "说说想去哪、几天、预算、和谁，比如：周末去深圳，预算两千，一个人，想吃沙井蚝"

text = st.chat_input(placeholder)
if text:
    text = text.strip()
    if text:
        st.session_state["chat"].append(("user", text))
        try:
            if pending:
                graph_input = Command(resume=text)
            else:
                st.session_state["started"] = True
                graph_input = {"messages": [{"role": "user", "content": text}]}
            payload, final_state = _stream_run(graph_input, _config())
            if payload is not None:
                st.session_state["pending"] = payload
                st.session_state["final_state"] = None
            else:
                st.session_state["pending"] = None
                st.session_state["final_state"] = final_state
        except Exception as e:
            st.session_state["sid"] = uuid.uuid4().hex
            st.session_state["pending"] = None
            st.session_state["final_state"] = {
                "reply": f"流程运行出错（已重置会话，可直接再试一次）：{type(e).__name__}: {e}",
                "error": "exception",
            }
        st.rerun()
