"""
LangGraph Supervisor Adapter.

Uses the official langgraph-supervisor-py library for multi-agent orchestration.
Supervisor automatically routes to specialized agents via tool-based handoffs.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langgraph_supervisor import create_supervisor
from pydantic import SecretStr

from common.logger import get_logger
from domain.interfaces import SummaryPort
from domain.interfaces.orchestration import (
    OrchestrationInput,
    OrchestrationOutput,
    OrchestratorPort,
    SupervisorPort,
)
from infrastructure.adapters.summary import ConversationSummaryService
from settings.llm import llm_settings

logger = get_logger(__name__)


class LangGraphSupervisorAdapter(SupervisorPort):
    """Official LangGraph Supervisor implementation.

    Uses langgraph-supervisor-py for automatic agent routing.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        checkpointer: Any = None,
        summaries: SummaryPort | None = None,
    ) -> None:
        self._api_key = api_key
        self._model_name = model
        self._model = ChatOpenAI(api_key=SecretStr(api_key), model=model)
        self._agents: dict[str, Any] = {}
        self._compiled_supervisor: Any = None
        self._checkpointer = checkpointer
        self._summaries = summaries or ConversationSummaryService(
            store=None,
            trigger_tokens=llm_settings.summarization_trigger_tokens,
            summary_tokens=llm_settings.summarization_summary_tokens,
            enabled=False,
        )

    async def close(self) -> None:
        """Close HTTP connections gracefully."""
        # ChatOpenAI uses httpx under the hood via OpenAI client
        # Access the underlying httpx client properly
        try:
            if hasattr(self._model, "async_client") and self._model.async_client:
                http_client = getattr(self._model.async_client, "_client", None)
                if http_client and hasattr(http_client, "aclose"):
                    await http_client.aclose()
        except Exception:
            pass  # Best effort cleanup

    async def route(self, input_: OrchestrationInput) -> str:
        """Route is handled automatically by supervisor."""
        # With langgraph-supervisor, routing is automatic
        # This method exists for interface compatibility
        return "supervisor"

    async def delegate(self, agent_name: str, input_: OrchestrationInput) -> OrchestrationOutput:
        """Delegate to supervisor - it handles routing."""
        supervisor = self._get_or_build_supervisor()
        summary = self._summaries.get_summary(input_.session_id, input_.context)
        messages = _input_messages(input_.message, summary, input_.context)
        result = await supervisor.ainvoke(
            {"messages": messages},
            {"configurable": _tool_config(input_)},
        )
        self._summaries.maybe_schedule(
            input_.session_id,
            input_.context,
            result.get("messages", []),
            self._summarize_async,
        )
        return _to_output(result)

    async def _summarize_async(self, transcript: str, summary_tokens: int) -> str:
        """Create compact rolling summary (background task callback)."""
        response = await self._model.ainvoke(
            [
                {
                    "role": "system",
                    "content": (
                        "Summarize this conversation for future continuity. "
                        "Keep stable facts, preferences, goals, current emotional context, "
                        "and unresolved threads. Be concise and factual."
                    ),
                },
                {"role": "user", "content": transcript},
            ],
            max_tokens=summary_tokens,
        )
        return _normalize_content(response.content)

    async def record_turn(self, session_id: str, user_msg: str, assistant_msg: str) -> None:
        """Record a conversation turn without invoking the LLM."""
        supervisor = self._get_or_build_supervisor()
        config = {"configurable": {"thread_id": session_id}}
        await _update_state(supervisor, config, user_msg, assistant_msg)

    def register_agent(self, name: str, agent: OrchestratorPort) -> None:
        """Register a LangGraph agent (not OrchestratorPort for now)."""
        # For langgraph-supervisor, we need actual LangGraph agents
        # This stores them for supervisor compilation
        self._agents[name] = agent
        self._compiled_supervisor = None  # Reset to recompile
        logger.info("Agent registered", name=name)

    def register_react_agent(
        self,
        name: str,
        tools: list,
        prompt: str,
    ) -> None:
        """Register a ReAct agent with tools."""
        agent = create_react_agent(
            model=self._model,
            tools=tools,
            name=name,
            prompt=prompt,
        )
        self._agents[name] = agent
        self._compiled_supervisor = None
        logger.info("ReAct agent registered", name=name, tools=len(tools))

    def get_compiled_graph(self) -> Any:
        """Get the compiled LangGraph supervisor (for LiveKit integration)."""
        return self._get_or_build_supervisor()

    def _get_or_build_supervisor(self) -> Any:
        """Get or build the compiled supervisor."""
        if self._compiled_supervisor:
            return self._compiled_supervisor
        if not self._agents:
            raise ValueError("No agents registered with supervisor")
        workflow = create_supervisor(
            agents=list(self._agents.values()),
            model=self._model,
            prompt=_supervisor_prompt(list(self._agents.keys())),
            output_mode="last_message",
            add_handoff_messages=False,
            add_handoff_back_messages=False,
        )
        self._compiled_supervisor = workflow.compile(checkpointer=self._checkpointer)
        logger.info(
            "Supervisor compiled",
            agents=list(self._agents.keys()),
            checkpointer=type(self._checkpointer).__name__,
        )
        return self._compiled_supervisor


class SupervisorOrchestrator(OrchestratorPort):
    """Wraps LangGraphSupervisorAdapter as OrchestratorPort."""

    def __init__(self, supervisor: LangGraphSupervisorAdapter) -> None:
        self._supervisor = supervisor

    async def invoke(self, input_: OrchestrationInput) -> OrchestrationOutput:
        """Invoke supervisor."""
        return await self._supervisor.delegate("supervisor", input_)

    async def stream(self, input_: OrchestrationInput) -> AsyncIterator[str]:
        """Stream not yet implemented for supervisor."""
        result = await self.invoke(input_)
        yield result.message

    async def close(self) -> None:
        """Close supervisor connections."""
        await self._supervisor.close()


# --- Helpers ---


def _supervisor_prompt(agent_names: list[str]) -> str:
    """Build supervisor system prompt."""
    agents_desc = _agents_description(agent_names)
    return f"""You are Homunculy, a single AI mind using specialized internal skills.

Available agents:
{agents_desc}

Route user requests to the appropriate agent based on their expertise.
For general conversation, use the companion agent.
For technical questions, use the appropriate specialist.

Critical response style rules:
- Never narrate internal routing, delegation, or handoffs.
- Never say "I'm back", "transferring", "handing off", or similar orchestration phrases.
- Continue as one continuous persona across turns.
- Output only the final user-facing response.

Be helpful, friendly, and natural."""


def _agents_description(names: list[str]) -> str:
    """Generate agent descriptions."""
    descriptions = {
        "companion": "- companion: Friendly conversational AI for general chat",
        "math_expert": "- math_expert: Handles calculations and math problems",
        "researcher": "- researcher: Searches for information and facts",
        "coder": "- coder: Helps with programming and code questions",
    }
    lines = [descriptions.get(n, f"- {n}: Specialized agent") for n in names]
    return "\n".join(lines)


def _to_output(result: dict) -> OrchestrationOutput:
    """Convert LangGraph result to output."""
    messages = result.get("messages", [])
    if not messages:
        return OrchestrationOutput(message="")
    # Debug log all messages
    for i, msg in enumerate(messages):
        logger.debug(
            "Supervisor message",
            index=i,
            role=_message_role(msg),
            name=_message_name(msg),
            content=_message_content(msg)[:100] if _message_content(msg) else "",
        )
    content = _select_visible_content(messages)
    logger.debug("Selected content", content=content[:100] if content else "")
    return OrchestrationOutput(message=content)


def _build_environment_context(context: dict | None) -> str:
    """Build an environment awareness blurb from context metadata.

    Tells the AI *where* it is operating (group vs DM, which channel,
    who the sender is, who else is present).  Returns an empty string
    when there is nothing useful to inject.
    """
    if not context:
        return ""

    channel = context.get("channel", "")
    source_type = context.get("source_type") or context.get("line_source_type", "")
    sender_name = context.get("sender_name") or context.get("user_name", "")
    sender_id = context.get("sender_id") or context.get("user_id", "")
    target_id = context.get("target_id") or context.get("line_conversation_id", "")
    member_count = context.get("line_conversation_member_count")

    parts: list[str] = []

    # Conversation type
    if source_type == "group":
        parts.append(
            f"You are currently inside a **group chat** on {channel or 'a messaging platform'}."
        )
        if target_id:
            parts.append(f"Group ID: {target_id}")
    elif source_type == "room":
        parts.append(
            f"You are currently inside a **multi-user room** on {channel or 'a messaging platform'}."
        )
    else:
        if channel:
            parts.append(f"You are in a **1-on-1 direct message** on {channel}.")

    # Sender
    if sender_name:
        parts.append(f"The person talking to you right now is **{sender_name}** (ID: {sender_id}).")
    elif sender_id:
        parts.append(f"The current sender ID is {sender_id}.")

    # Participant list
    member_ids = context.get("line_conversation_member_ids")
    members_with_names = context.get("line_conversation_members")

    if isinstance(members_with_names, list) and members_with_names:
        # Prefer named members for richer context
        labels = []
        for m in members_with_names:
            if isinstance(m, dict):
                name = m.get("display_name", "")
                uid = m.get("user_id", "")
                labels.append(f"{name} ({uid})" if name else uid)
        if labels:
            parts.append(
                f"Known members in this conversation ({len(labels)}): " + ", ".join(labels) + "."
            )
    elif isinstance(member_ids, list) and member_ids:
        parts.append(
            f"Known members in this conversation ({len(member_ids)}): "
            + ", ".join(str(mid) for mid in member_ids)
            + "."
        )
    elif member_count:
        parts.append(f"There are approximately {member_count} members in this conversation.")

    if not parts:
        return ""

    return "[Conversation Environment — internal context, do not repeat verbatim]\n" + "\n".join(
        parts
    )


def _input_messages(
    message: str,
    summary: str | None,
    context: dict | None = None,
) -> list[dict[str, str]]:
    """Build invoke message list with environment context and optional summary."""
    msgs: list[dict[str, str]] = []

    env = _build_environment_context(context)
    if env:
        msgs.append({"role": "system", "content": env})

    if summary:
        msgs.append(
            {
                "role": "system",
                "content": f"Conversation continuity summary (internal context):\n{summary}",
            }
        )

    msgs.append({"role": "user", "content": message})
    return msgs


def _tool_config(input_: OrchestrationInput) -> dict[str, str]:
    """Build configurable context for tool calls.

    Exposes thread + selected channel metadata so tools can operate without
    leaking infrastructure details into prompts.
    """
    configurable: dict[str, str] = {"thread_id": input_.session_id}
    context = input_.context or {}

    keys = (
        "tenant_id",
        "channel",
        "user_id",
        "sender_id",
        "source_type",
        "target_id",
        "line_source_type",
        "line_conversation_id",
    )
    for key in keys:
        value = context.get(key)
        if isinstance(value, str) and value:
            configurable[key] = value

    if "user_id" not in configurable and "sender_id" in configurable:
        configurable["user_id"] = configurable["sender_id"]

    return configurable


def _select_visible_content(messages: list[Any]) -> str:
    """Pick the most user-visible assistant content.

    Skips:
    - Tool messages
    - Supervisor handoff messages
    - Empty messages
    """
    for idx in range(len(messages) - 1, -1, -1):
        msg = messages[idx]
        content = _message_content(msg)
        if not content:
            continue
        if not _is_user_visible(msg):
            continue
        # Skip handoff messages from supervisor
        if _is_handoff_message(content):
            continue
        logger.debug(
            "Selected visible message",
            index=idx,
            role=_message_role(msg),
            name=_message_name(msg),
        )
        return content
    # Fallback: find ANY assistant content that's not a handoff
    for idx in range(len(messages) - 1, -1, -1):
        msg = messages[idx]
        content = _message_content(msg)
        if content and not _is_handoff_message(content):
            logger.debug(
                "Selected fallback message",
                index=idx,
                role=_message_role(msg),
                name=_message_name(msg),
            )
            return content
    logger.debug("Selected terminal fallback", index=len(messages) - 1)
    return _message_content(messages[-1])


def _is_handoff_message(content: str) -> bool:
    """Check if this is a supervisor handoff message."""
    lower = content.lower()
    handoff_phrases = [
        "transferring to",
        "transferring back",
        "successfully transferred",
        "handing off to",
        "routing to",
        "delegating to",
        "transfer_to_",
        "i'm back",
        "i am back",
    ]
    return any(phrase in lower for phrase in handoff_phrases)


def _message_content(msg: Any) -> str:
    """Get content from a message-like object."""
    if hasattr(msg, "content"):
        return msg.content or ""
    if isinstance(msg, dict):
        return msg.get("content") or ""
    return str(msg)


def _normalize_content(content: Any) -> str:
    """Normalize LLM content payload to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for chunk in content:
            if isinstance(chunk, dict):
                text = chunk.get("text")
                if text:
                    parts.append(str(text))
        return "\n".join(parts)
    return str(content or "")


def _message_role(msg: Any) -> str:
    """Get role/type from a message-like object."""
    if hasattr(msg, "type"):
        return str(msg.type)
    if isinstance(msg, dict):
        return str(msg.get("role") or "")
    return ""


def _message_name(msg: Any) -> str:
    """Get name from a message-like object."""
    if hasattr(msg, "name"):
        return str(msg.name)
    if isinstance(msg, dict):
        return str(msg.get("name") or "")
    return ""


def _is_user_visible(msg: Any) -> bool:
    """True if this message should be shown to the user."""
    role = _message_role(msg)
    if role in {"tool", "function"}:
        return False
    if role in {"human", "user"}:
        return False
    return role in {"assistant", "ai"}


async def _update_state(graph: Any, config: dict, user_msg: str, assistant_msg: str) -> None:
    """Inject a user+assistant turn into the checkpoint."""
    from langchain_core.messages import AIMessage, HumanMessage

    try:
        await graph.aupdate_state(config, {"messages": [HumanMessage(content=user_msg)]})
        await graph.aupdate_state(config, {"messages": [AIMessage(content=assistant_msg)]})
        logger.debug("Recorded reflex turn", thread=config["configurable"]["thread_id"])
    except Exception:
        logger.warning("Failed to record reflex turn", exc_info=True)
