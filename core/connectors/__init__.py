"""Connectors package providing a unified interface over Real APIs and Practice stand-ins."""

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorMode,
    ConnectorSendResult,
)
from core.connectors.registry import (
    CONNECTOR_CATALOG,
    check_connection_health,
    is_practice_mode_active,
    list_client_connections,
    sync_client_connections,
    toggle_connection_mode,
)

__all__ = [
    "BaseConnector",
    "CONNECTOR_CATALOG",
    "ConnectorFetchResult",
    "ConnectorHealth",
    "ConnectorMode",
    "ConnectorSendResult",
    "check_connection_health",
    "is_practice_mode_active",
    "list_client_connections",
    "sync_client_connections",
    "toggle_connection_mode",
]
