"""LLM service port (interface)."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from domain.entities import AgentConfiguration, AgentResponse
from domain.interfaces.context import ContextMap


class LLMPort(ABC):
    """LLM interactions contract."""

    @abstractmethod
    async def chat(
        self,
        config: AgentConfiguration,
        message: str,
        context: ContextMap | None = None,
    ) -> AgentResponse:
        """Send one chat message."""
        ...

    @abstractmethod
    def stream_chat(
        self,
        config: AgentConfiguration,
        message: str,
        context: ContextMap | None = None,
    ) -> AsyncIterator[str]:
        """Stream chat response chunks."""
        ...
