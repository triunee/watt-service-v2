"""대화 한 턴을 푸는 바깥 그래프. 순서만 정한다.

시작 → understand ─되묻기→ clarify → 끝
            └─그 밖→ answer_turn → remember → 끝
"""

from __future__ import annotations

from functools import cache

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .nodes.answer_turn import answer_turn_node
from .nodes.clarify import clarify_node
from .nodes.remember import remember_node
from .nodes.understand import understand_node
from .routes import ANSWER_TURN, ASK_BACK, REMEMBER, UNDERSTAND, after_understand
from .state import DialogueContext, DialogueState


@cache
def dialogue_graph() -> CompiledStateGraph:
    graph = StateGraph(DialogueState, context_schema=DialogueContext)
    graph.add_node(UNDERSTAND, understand_node)
    graph.add_node(ANSWER_TURN, answer_turn_node)
    graph.add_node(REMEMBER, remember_node)
    graph.add_node(ASK_BACK, clarify_node)

    graph.add_edge(START, UNDERSTAND)
    graph.add_conditional_edges(UNDERSTAND, after_understand, [ANSWER_TURN, ASK_BACK])
    graph.add_edge(ANSWER_TURN, REMEMBER)
    graph.add_edge(REMEMBER, END)
    graph.add_edge(ASK_BACK, END)
    return graph.compile()
