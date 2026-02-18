"""Unit tests for Supervisor Adapter - Output Selection Logic.

Tests behavior through the public LangGraphSupervisorAdapter.delegate() method
which coordinates all internal message parsing and content selection logic.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.interfaces.orchestration import OrchestrationInput
from infrastructure.adapters.orchestration.supervisor.adapter import (
    LangGraphSupervisorAdapter,
    _build_environment_context,
    _input_messages,
    _tool_config,
)


@pytest.fixture
def sample_input() -> OrchestrationInput:
    """Create sample orchestration input."""
    return OrchestrationInput(message="Hello", session_id="test-session")


@pytest.fixture
def adapter() -> LangGraphSupervisorAdapter:
    """Create adapter with test API key."""
    return LangGraphSupervisorAdapter(api_key="test-key", model="gpt-4o-mini")


async def _delegate_with_messages(
    adapter: LangGraphSupervisorAdapter,
    messages: list,
    input_: OrchestrationInput,
) -> str:
    """Helper to delegate with mocked messages and return result."""
    mock_graph = AsyncMock()
    mock_graph.ainvoke = AsyncMock(return_value={"messages": messages})

    with patch.object(adapter, "_get_or_build_supervisor", return_value=mock_graph):
        result = await adapter.delegate("supervisor", input_)
    return result.message


class TestAdapterMessageExtraction:
    """Test message content extraction via delegate."""

    @pytest.mark.asyncio
    async def test_extracts_content_from_object(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Extract content from object with content attr."""
        result = await _delegate_with_messages(
            adapter, [_make_msg("ai", "helper", "Hello world")], sample_input
        )
        assert result == "Hello world"

    @pytest.mark.asyncio
    async def test_extracts_content_from_dict(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Extract content from dict message format."""
        result = await _delegate_with_messages(
            adapter, [{"role": "assistant", "content": "Hello dict"}], sample_input
        )
        assert result == "Hello dict"


class TestAdapterVisibility:
    """Test user visibility logic via delegate."""

    @pytest.mark.asyncio
    async def test_tool_message_not_visible(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Tool messages should not be selected over assistant messages."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "companion", "Real response"),
                _make_msg("tool", "search", "tool output"),
            ],
            sample_input,
        )
        assert result == "Real response"

    @pytest.mark.asyncio
    async def test_supervisor_visible_when_not_handoff(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Non-handoff supervisor messages should be selectable."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "companion", "Agent response"),
                _make_msg("ai", "supervisor", "Supervisor internal"),
            ],
            sample_input,
        )
        assert result == "Supervisor internal"

    @pytest.mark.asyncio
    async def test_assistant_visible(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Regular assistant messages should be selected."""
        result = await _delegate_with_messages(
            adapter, [_make_msg("assistant", "companion", "Hi there!")], sample_input
        )
        assert result == "Hi there!"

    @pytest.mark.asyncio
    async def test_ai_visible(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """AI type messages should be selected."""
        result = await _delegate_with_messages(
            adapter, [_make_msg("ai", "helper", "Hello from AI")], sample_input
        )
        assert result == "Hello from AI"


class TestAdapterHandoffDetection:
    """Test handoff message filtering via delegate."""

    @pytest.mark.asyncio
    async def test_transferring_to_skipped(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """'Transferring to X' messages should be skipped for real content."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "companion", "Real answer"),
                _make_msg("ai", "supervisor", "Transferring to companion"),
            ],
            sample_input,
        )
        assert result == "Real answer"

    @pytest.mark.asyncio
    async def test_transferring_back_skipped(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """'Transferring back to supervisor' should be skipped."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "companion", "Helpful response"),
                _make_msg("ai", "supervisor", "Transferring back to supervisor"),
            ],
            sample_input,
        )
        assert result == "Helpful response"

    @pytest.mark.asyncio
    async def test_handing_off_skipped(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """'Handing off to X' should be skipped."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "researcher", "Found the info"),
                _make_msg("ai", "supervisor", "Handing off to researcher"),
            ],
            sample_input,
        )
        assert result == "Found the info"

    @pytest.mark.asyncio
    async def test_normal_message_selected(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Normal messages without handoff phrases should be selected."""
        result = await _delegate_with_messages(
            adapter, [_make_msg("ai", "helper", "Hello! How can I help?")], sample_input
        )
        assert result == "Hello! How can I help?"

    @pytest.mark.asyncio
    async def test_handoff_case_insensitive(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Handoff detection is case insensitive."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "companion", "Actual response"),
                _make_msg("ai", "supervisor", "TRANSFERRING TO AGENT"),
            ],
            sample_input,
        )
        assert result == "Actual response"


class TestAdapterContentSelection:
    """Test content selection from message list via delegate."""

    @pytest.mark.asyncio
    async def test_selects_last_visible_assistant(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Should select last visible assistant message."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("user", "user", "Hi"),
                _make_msg("ai", "companion", "Hello! I'm here to help."),
                _make_msg("ai", "supervisor", "Transferring back to supervisor"),
            ],
            sample_input,
        )
        assert result == "Hello! I'm here to help."

    @pytest.mark.asyncio
    async def test_prefers_latest_non_handoff_supervisor_reply(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Regression: do not reuse stale companion text from previous turns."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "companion", "Older companion reply"),
                _make_msg("ai", "supervisor", "Latest final reply"),
            ],
            sample_input,
        )
        assert result == "Latest final reply"

    @pytest.mark.asyncio
    async def test_skips_tool_messages(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Should skip tool messages."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("user", "", "Search for cats"),
                _make_msg("tool", "search", '{"results": ["cat1", "cat2"]}'),
                _make_msg("ai", "researcher", "I found 2 cats!"),
            ],
            sample_input,
        )
        assert result == "I found 2 cats!"

    @pytest.mark.asyncio
    async def test_skips_supervisor_handoff(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Should skip supervisor handoff messages."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("user", "", "Hello"),
                _make_msg("ai", "companion", "Hi there! Nice to meet you."),
                _make_msg("ai", "supervisor", "Transferring back to supervisor"),
            ],
            sample_input,
        )
        assert result == "Hi there! Nice to meet you."

    @pytest.mark.asyncio
    async def test_fallback_to_any_content(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Should fallback to any non-handoff content when all are handoffs."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("ai", "supervisor", "Transferring to companion"),
                _make_msg("ai", "supervisor", "Transferring back to supervisor"),
            ],
            sample_input,
        )
        # Last message is returned as final fallback
        assert "Transferring" in result

    @pytest.mark.asyncio
    async def test_complex_conversation(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Test a realistic multi-turn conversation."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("user", "", "What is 2+2?"),
                _make_msg("ai", "supervisor", "Transferring to math_expert"),
                _make_msg("tool", "transfer_to_math_expert", ""),
                _make_msg("ai", "math_expert", "2 + 2 equals 4!"),
                _make_msg("ai", "supervisor", "Transferring back to supervisor"),
            ],
            sample_input,
        )
        assert result == "2 + 2 equals 4!"


class TestAdapterEdgeCases:
    """Test edge cases for output conversion."""

    @pytest.mark.asyncio
    async def test_empty_messages(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Empty messages should return empty output."""
        result = await _delegate_with_messages(adapter, [], sample_input)
        assert result == ""

    @pytest.mark.asyncio
    async def test_returns_subagent_response(
        self, adapter: LangGraphSupervisorAdapter, sample_input: OrchestrationInput
    ) -> None:
        """Should return subagent response, not handoff."""
        result = await _delegate_with_messages(
            adapter,
            [
                _make_msg("user", "", "Hi"),
                _make_msg("ai", "companion", "Hello friend!"),
                _make_msg("ai", "supervisor", "Transferring back to supervisor"),
            ],
            sample_input,
        )
        assert result == "Hello friend!"


class TestSupervisorCompileConfig:
    """Test create_supervisor compile configuration."""

    def test_disables_handoff_messages_when_compiling(self) -> None:
        """Compilation should suppress handoff chatter in history."""
        adapter = LangGraphSupervisorAdapter(api_key="test-key", model="gpt-4o-mini")
        adapter._agents = {"companion": MagicMock()}  # noqa: SLF001

        workflow = MagicMock()
        workflow.compile.return_value = MagicMock()

        with patch(
            "infrastructure.adapters.orchestration.supervisor.adapter.create_supervisor",
            return_value=workflow,
        ) as create_supervisor_mock:
            adapter._get_or_build_supervisor()  # noqa: SLF001

        kwargs = create_supervisor_mock.call_args.kwargs
        assert kwargs["output_mode"] == "last_message"
        assert kwargs["add_handoff_messages"] is False
        assert kwargs["add_handoff_back_messages"] is False


def _make_msg(role: str, name: str, content: str) -> MagicMock:
    """Create a mock message."""
    msg = MagicMock()
    msg.type = role
    msg.name = name
    msg.content = content
    return msg


# =============================================================================
# Environment Context Injection
# =============================================================================


class TestEnvironmentContext:
    """Test _build_environment_context produces correct environment blurbs."""

    def test_empty_context_returns_empty(self) -> None:
        assert _build_environment_context(None) == ""
        assert _build_environment_context({}) == ""

    def test_group_chat_detected(self) -> None:
        ctx = {"channel": "line", "source_type": "group", "target_id": "G123"}
        result = _build_environment_context(ctx)
        assert "group chat" in result
        assert "line" in result
        assert "G123" in result

    def test_direct_message_detected(self) -> None:
        ctx = {"channel": "line", "source_type": "user"}
        result = _build_environment_context(ctx)
        assert "1-on-1 direct message" in result

    def test_sender_name_included(self) -> None:
        ctx = {
            "channel": "line",
            "source_type": "group",
            "sender_name": "Tonkla",
            "sender_id": "U999",
        }
        result = _build_environment_context(ctx)
        assert "Tonkla" in result
        assert "U999" in result

    def test_member_ids_listed(self) -> None:
        ctx = {
            "channel": "line",
            "source_type": "group",
            "line_conversation_member_ids": ["U1", "U2", "U3"],
        }
        result = _build_environment_context(ctx)
        assert "U1" in result
        assert "3" in result

    def test_named_members_preferred(self) -> None:
        ctx = {
            "channel": "line",
            "source_type": "group",
            "line_conversation_member_ids": ["U1", "U2"],
            "line_conversation_members": [
                {"user_id": "U1", "display_name": "Alice"},
                {"user_id": "U2", "display_name": "Bob"},
            ],
        }
        result = _build_environment_context(ctx)
        assert "Alice" in result
        assert "Bob" in result

    def test_member_count_fallback(self) -> None:
        ctx = {
            "channel": "line",
            "source_type": "group",
            "line_conversation_member_count": 5,
        }
        result = _build_environment_context(ctx)
        assert "5" in result


class TestInputMessagesWithContext:
    """Test _input_messages includes environment context."""

    def test_no_context_no_summary(self) -> None:
        msgs = _input_messages("hi", None)
        assert len(msgs) == 1
        assert msgs[0] == {"role": "user", "content": "hi"}

    def test_context_prepended_as_system(self) -> None:
        ctx = {"channel": "line", "source_type": "group", "target_id": "G1"}
        msgs = _input_messages("hello", None, ctx)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "system"
        assert "group chat" in msgs[0]["content"]
        assert msgs[1] == {"role": "user", "content": "hello"}

    def test_summary_and_context(self) -> None:
        ctx = {"channel": "line", "source_type": "group", "target_id": "G1"}
        msgs = _input_messages("yo", "Previous summary", ctx)
        assert len(msgs) == 3
        assert msgs[0]["role"] == "system"  # environment
        assert msgs[1]["role"] == "system"  # summary
        assert "Previous summary" in msgs[1]["content"]
        assert msgs[2] == {"role": "user", "content": "yo"}


class TestToolConfig:
    """Test _tool_config exposes required runtime fields to tools."""

    def test_includes_thread_and_context_fields(self) -> None:
        input_ = OrchestrationInput(
            message="hello",
            session_id="thread-1",
            context={
                "tenant_id": "t1",
                "channel": "line",
                "sender_id": "U1",
                "source_type": "group",
                "target_id": "C1",
            },
        )

        cfg = _tool_config(input_)

        assert cfg["thread_id"] == "thread-1"
        assert cfg["tenant_id"] == "t1"
        assert cfg["channel"] == "line"
        assert cfg["sender_id"] == "U1"
        assert cfg["source_type"] == "group"
        assert cfg["target_id"] == "C1"
        assert cfg["user_id"] == "U1"

    def test_prefers_explicit_user_id(self) -> None:
        input_ = OrchestrationInput(
            message="hello",
            session_id="thread-1",
            context={
                "user_id": "U9",
                "sender_id": "U1",
            },
        )

        cfg = _tool_config(input_)
        assert cfg["user_id"] == "U9"
