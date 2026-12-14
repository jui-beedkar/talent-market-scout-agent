"""LangGraph StateGraph compilation for Joveo Talent Market Scout."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from app.config import Settings, get_settings
from app.graph.gemini_compat import ThoughtSignatureChatGoogleGenerativeAI
from app.graph.nodes import GraphNodes
from app.graph.state import AgentState
from app.tools.jobs import search_jobs


def create_gemini_llm(settings: Settings | None = None) -> ThoughtSignatureChatGoogleGenerativeAI:
    """Create the configured Gemini chat model preserving thought signatures."""
    resolved = settings or get_settings()
    api_key = resolved.require_gemini_api_key()
    return ThoughtSignatureChatGoogleGenerativeAI(
        model=resolved.gemini_model,
        google_api_key=api_key,
        temperature=resolved.gemini_temperature,
        timeout=resolved.gemini_timeout_seconds,
        max_retries=1,
    )


def build_graph(
    *,
    llm: BaseChatModel | None = None,
    tools: list[Any] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    settings: Settings | None = None,
    min_postings: int | None = None,
    max_retries: int | None = None,
    max_tool_iterations: int = 3,
):
    """Compile the Talent Market Scout StateGraph with MemorySaver checkpointing."""
    resolved_settings = settings or get_settings()
    active_llm = llm or create_gemini_llm(resolved_settings)
    active_tools = tools if tools is not None else [search_jobs]
    active_checkpointer = checkpointer if checkpointer is not None else MemorySaver()

    nodes = GraphNodes(
        llm=active_llm,
        tools=active_tools,
        settings=resolved_settings,
        min_postings=min_postings,
        max_retries=max_retries,
        max_tool_iterations=max_tool_iterations,
    )

    builder = StateGraph(AgentState)
    builder.add_node("intake_clarity", nodes.intake_clarity)
    builder.add_node("clarify", nodes.clarify)
    builder.add_node("plan_search", nodes.plan_search)
    builder.add_node("fetch_agent", nodes.fetch_agent)
    builder.add_node("tools", ToolNode(active_tools))
    builder.add_node("process_results", nodes.process_results)
    builder.add_node("broaden_search", nodes.broaden_search)
    builder.add_node("finalize", nodes.finalize)
    builder.add_node("analyze_market", nodes.analyze_market)
    builder.add_node("generate_brief", nodes.generate_brief)

    builder.add_edge(START, "intake_clarity")
    builder.add_conditional_edges(
        "intake_clarity",
        nodes.route_after_clarity,
        {
            "clarify": "clarify",
            "plan_search": "plan_search",
        },
    )
    builder.add_edge("clarify", "plan_search")
    builder.add_edge("plan_search", "fetch_agent")
    builder.add_conditional_edges(
        "fetch_agent",
        nodes.route_after_fetch_agent,
        {
            "tools": "tools",
            "process_results": "process_results",
        },
    )
    builder.add_edge("tools", "fetch_agent")
    builder.add_conditional_edges(
        "process_results",
        nodes.route_after_results,
        {
            "broaden_search": "broaden_search",
            "analyze_market": "analyze_market",
        },
    )
    builder.add_edge("broaden_search", "fetch_agent")
    builder.add_edge("analyze_market", "generate_brief")
    builder.add_edge("generate_brief", END)
    builder.add_edge("finalize", END)

    return builder.compile(checkpointer=active_checkpointer)
