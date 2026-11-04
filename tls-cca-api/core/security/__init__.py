"""Security primitives shared by domain services."""

from .system_actor import SystemActor, create_system_actor, is_system_actor

__all__ = ["SystemActor", "create_system_actor", "is_system_actor"]
