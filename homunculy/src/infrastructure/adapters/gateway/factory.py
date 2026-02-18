"""Gateway adapter factory helpers."""

from application.services.participant_sync import ParticipantSyncService
from domain.interfaces import (
    ChannelClientPort,
    ChannelContextPort,
    OrchestratorPort,
    SessionStorePort,
    TenantPolicyPort,
)
from domain.interfaces.participant import ParticipantRegistryPort
from infrastructure.adapters.channels import LineChannelClient, LineChannelContextAdapter
from infrastructure.adapters.gateway.orchestrator import GatewayOrchestrator
from infrastructure.adapters.gateway.policy import AllowAllTenantPolicy
from infrastructure.adapters.gateway.token_provider import ConfigTokenProvider
from infrastructure.persistence.participant import (
    InMemoryParticipantRegistry,
    SQLiteParticipantRegistry,
)
from infrastructure.persistence.session import (
    InMemorySessionStore,
    RedisLiteSessionStore,
    SQLiteSessionStore,
)
from settings.config import settings


def create_channel_client() -> ChannelClientPort:
    """Create channel client (LINE stub by default)."""
    return LineChannelClient(create_token_provider())


def create_participant_registry() -> ParticipantRegistryPort:
    """Create participant registry implementation."""
    cfg = settings.gateway
    if cfg.use_sqlite:
        return SQLiteParticipantRegistry(cfg.sqlite_file)
    return InMemoryParticipantRegistry()


def create_participant_sync(registry: ParticipantRegistryPort) -> ParticipantSyncService:
    """Create participant sync service."""
    return ParticipantSyncService(registry)


def create_channel_context(
    participant_sync: ParticipantSyncService | None = None,
) -> ChannelContextPort:
    """Create channel context enricher with optional persistence."""
    return LineChannelContextAdapter(create_token_provider(), participant_sync)


def create_session_store() -> SessionStorePort:
    """Create session store implementation."""
    return _sqlite_store() or _embedded_store() or InMemorySessionStore()


def _sqlite_store() -> SessionStorePort | None:
    """Create SQLite store if enabled."""
    cfg = settings.gateway
    return SQLiteSessionStore(cfg.sqlite_file) if cfg.use_sqlite else None


def _embedded_store() -> SessionStorePort | None:
    """Create embedded Redis store if enabled."""
    cfg = settings.gateway
    if not cfg.redis_embedded:
        return None
    try:
        return RedisLiteSessionStore(cfg.redis_file)
    except RuntimeError:
        return None


def create_tenant_policy() -> TenantPolicyPort:
    """Create tenant policy implementation."""
    return AllowAllTenantPolicy()


def create_token_provider() -> ConfigTokenProvider:
    """Create channel token provider."""
    return ConfigTokenProvider()


def create_gateway_orchestrator(dual_system) -> OrchestratorPort:
    """Create gateway orchestrator wrapper."""
    return GatewayOrchestrator(dual_system)
