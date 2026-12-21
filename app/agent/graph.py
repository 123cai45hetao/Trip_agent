"""LangGraph 编排：把各节点连成固定流程并支持中断恢复与反馈重选。"""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agent import nodes
from app.agent.state import TripState


def build_graph(checkpointer=None):
    """编译状态图；传入 checkpointer（如 MemorySaver）才能用 interrupt 中断追问。"""
    g = StateGraph(TripState)

    g.add_node("parse", nodes.node_parse)
    g.add_node("clarify", nodes.node_clarify)
    g.add_node("kb_match", nodes.node_kb_match)
    g.add_node("research", nodes.node_research)
    g.add_node("poi_verify", nodes.node_poi_verify)
    g.add_node("select", nodes.node_select)
    g.add_node("solve", nodes.node_solve)
    g.add_node("compose", nodes.node_compose)
    g.add_node("feedback", nodes.node_feedback)

    g.add_conditional_edges(START, nodes.route_entry, {"parse": "parse", "feedback": "feedback"})
    g.add_conditional_edges("parse", nodes.route_after_parse,
                            {"clarify": "clarify", "kb_match": "kb_match", "end": END})
    g.add_edge("clarify", "parse")
    g.add_edge("kb_match", "research")
    g.add_conditional_edges("research", nodes.route_after_research,
                            {"poi_verify": "poi_verify", "end": END})
    g.add_conditional_edges("poi_verify", nodes.route_after_poi_verify,
                            {"select": "select", "end": END})
    g.add_conditional_edges("select", nodes.route_after_select,
                            {"solve": "solve", "end": END})
    g.add_conditional_edges("solve", nodes.route_after_solve,
                            {"compose": "compose", "select": "select"})
    g.add_edge("compose", END)
    g.add_conditional_edges("feedback", nodes.route_after_feedback,
                            {"select": "select", "parse": "parse", "end": END})
    return g.compile(checkpointer=checkpointer)


def new_memory_graph():
    """建一张用内存保存会话的状态图（短期记忆：进程内有效，不落盘）。"""
    return build_graph(MemorySaver())
