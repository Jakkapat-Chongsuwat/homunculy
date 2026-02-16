"""Summary port for non-blocking conversation summarization."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Sequence

from domain.interfaces.context import ContextView

type SummarizeFn = Callable[[str, int], Awaitable[str]]


class SummaryPort(ABC):
    """Rolling summary contract."""

    @abstractmethod
    def get_summary(self, session_id: str, context: ContextView | None) -> str | None:
        """Read cached summary for a session."""
        ...

    @abstractmethod
    def maybe_schedule(
        self,
        session_id: str,
        context: ContextView | None,
        messages: Sequence[object],
        summarize_fn: SummarizeFn,
    ) -> None:
        """Schedule a background summary job when threshold is reached."""
        ...

    @abstractmethod
    async def drain(self) -> None:
        """Wait for scheduled jobs (tests/shutdown)."""
        ...
