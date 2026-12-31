"""LangGraph draft/critique loop over the free-model gateway. Filename: graph.py.

This is Evolve's first LangGraph consumer: a bounded generate -> critique
loop for a single task. The draft node produces a response; the critique
node checks it against the task and replies ``PASS`` or ``FAIL: <reason>``.
On FAIL (and rounds remaining) the graph loops back to the draft node with
the critique attached; otherwise it ends. All model calls go through
``EvolveFreeChatModel`` -> ``FreeModelRouter``, so the zero-cost policy,
key rotation and fallback apply to every node.
"""

from typing import TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

_DRAFT_SYSTEM = (
    "You are drafting a concise, correct response to an engineering task. "
    "If a previous critique is provided, address it explicitly."
)
_CRITIQUE_SYSTEM = (
    "You are a strict reviewer. Reply with exactly PASS if the draft fully "
    "addresses the task, otherwise reply FAIL: followed by one short reason."
)


class TaskState(TypedDict):
    """State carried through the draft/critique graph."""

    task: str
    draft: str
    critique: str
    rounds: int


def build_task_graph(model: BaseChatModel, max_rounds: int = 2) -> object:
    """Compile the draft/critique graph for one chat model.

    ``max_rounds`` bounds draft revisions so the loop always terminates.
    Returns the compiled LangGraph runnable (typed loosely because
    LangGraph's generic graph types vary across versions).
    """

    async def draft_node(state: TaskState) -> dict[str, object]:
        critique = state.get("critique", "")
        prompt = (
            f"Task: {state['task']}\n"
            f"Previous critique: {critique or 'none'}\n"
            f"Write draft version {state.get('rounds', 0) + 1}."
        )
        response = await model.ainvoke(
            [SystemMessage(content=_DRAFT_SYSTEM), HumanMessage(content=prompt)]
        )
        return {"draft": str(response.content), "rounds": state.get("rounds", 0) + 1}

    async def critique_node(state: TaskState) -> dict[str, object]:
        prompt = f"Task: {state['task']}\n\nDraft:\n{state.get('draft', '')}"
        response = await model.ainvoke(
            [SystemMessage(content=_CRITIQUE_SYSTEM), HumanMessage(content=prompt)]
        )
        return {"critique": str(response.content).strip()}

    def route_after_critique(state: TaskState) -> str:
        critique = state.get("critique", "")
        if critique.upper().startswith("PASS") or state.get("rounds", 0) >= max_rounds:
            return END
        return "draft"

    graph = StateGraph(TaskState)
    graph.add_node("draft", draft_node)
    graph.add_node("critique", critique_node)
    graph.add_edge(START, "draft")
    graph.add_edge("draft", "critique")
    graph.add_conditional_edges("critique", route_after_critique, {"draft": "draft", END: END})
    return graph.compile()


async def run_task(model: BaseChatModel, task: str, max_rounds: int = 2) -> TaskState:
    """Run the draft/critique graph once and return the final state."""
    compiled = build_task_graph(model, max_rounds=max_rounds)
    result = await compiled.ainvoke(  # type: ignore[attr-defined]
        {"task": task, "draft": "", "critique": "", "rounds": 0}
    )
    return TaskState(
        task=str(result["task"]),
        draft=str(result["draft"]),
        critique=str(result["critique"]),
        rounds=int(result["rounds"]),
    )
