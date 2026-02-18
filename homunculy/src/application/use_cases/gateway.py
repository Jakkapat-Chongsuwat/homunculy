"""Gateway routing use-case compatibility module.

Keeps legacy import path ``application.use_cases.gateway`` while the
implementation lives in ``application.services.gateway``.
"""

from application.services.gateway import (
    RouteInboundInput,
    RouteInboundOutput,
    RouteInboundService,
)

RouteInboundUseCase = RouteInboundService

__all__ = [
    "RouteInboundInput",
    "RouteInboundOutput",
    "RouteInboundUseCase",
]
