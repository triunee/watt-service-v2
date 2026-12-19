"""질문 하나를 푸는 그래프: 노드(`nodes/`)를 갈림길(`routes`)로 잇는다. 순서만 정하고 일은 하지 않는다.

    시작 → plan → execute → follow_up → compose → validate → detail → 끝
             │ ↖────┘ │                    ↑ │        │
             └───→ rules ──────────────────┘ └→ 끝    └→ 끝(실패)

`execute`와 `rules`도 실패하면 바로 끝난다.
"""

from __future__ import annotations

from functools import cache

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .nodes.compose import compose_node
from .nodes.detail import detail_node
from .nodes.execute import execute_node
from .nodes.follow_up import follow_up_node
from .nodes.plan import plan_node
from .nodes.rules import rules_node
from .nodes.validate import validate_node
from .routes import (
    COMPOSE,
    DETAIL,
    EXECUTE,
    FOLLOW_UP,
    PLAN,
    RULES,
    VALIDATE,
    after_compose,
    after_execute,
    after_plan,
    after_rules,
    after_validate,
)
from .state import TurnContext, TurnState


@cache
def turn_graph() -> CompiledStateGraph:
    """그래프는 한 번만 만들어 다시 쓴다. 질문마다 달라지는 값은 상태와 문맥에만 있다."""
    graph = StateGraph(TurnState, context_schema=TurnContext)
    graph.add_node(PLAN, plan_node)
    graph.add_node(EXECUTE, execute_node)
    graph.add_node(RULES, rules_node)
    graph.add_node(FOLLOW_UP, follow_up_node)
    graph.add_node(COMPOSE, compose_node)
    graph.add_node(VALIDATE, validate_node)
    graph.add_node(DETAIL, detail_node)

    graph.add_edge(START, PLAN)
    graph.add_conditional_edges(PLAN, after_plan, [EXECUTE, RULES])
    graph.add_conditional_edges(EXECUTE, after_execute, [END, RULES, PLAN, FOLLOW_UP])
    graph.add_conditional_edges(RULES, after_rules, [END, COMPOSE])
    graph.add_edge(FOLLOW_UP, COMPOSE)
    graph.add_conditional_edges(COMPOSE, after_compose, [END, VALIDATE])
    graph.add_conditional_edges(VALIDATE, after_validate, [END, DETAIL])
    graph.add_edge(DETAIL, END)
    return graph.compile()
