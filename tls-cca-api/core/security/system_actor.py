"""Explicit, permission-scoped identities for trusted internal automation.

A missing user is never an authorization grant. Background jobs and trusted
cross-domain consequences must deliberately create a SystemActor with a
source, reason, and the exact permission codes needed for that operation.
"""

from __future__ import annotations

from collections.abc import Iterable

_SYSTEM_ACTOR_SEAL = object()


class SystemActor:
    """Immutable service identity that is not a Django user account."""

    __slots__ = ("source", "reason", "permissions", "_seal")

    def __init__(
        self,
        *,
        source: str,
        reason: str,
        permissions: Iterable[str],
        _seal: object,
    ) -> None:
        if _seal is not _SYSTEM_ACTOR_SEAL:
            raise TypeError("SystemActor instances must be created by create_system_actor().")
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "permissions", frozenset(permissions))
        object.__setattr__(self, "_seal", _seal)

    def __setattr__(self, name, value):
        raise AttributeError("SystemActor instances are immutable.")

    @property
    def pk(self):
        """System identities deliberately have no user-table primary key."""
        return None

    @property
    def is_authenticated(self) -> bool:
        return False

    @property
    def is_superuser(self) -> bool:
        return False

    def __str__(self) -> str:
        return f"system:{self.source}"

    def __repr__(self) -> str:
        return f"SystemActor(source={self.source!r}, permissions={sorted(self.permissions)!r})"


def create_system_actor(
    *,
    source: str,
    reason: str,
    permissions: Iterable[str],
) -> SystemActor:
    """Create a trusted internal actor with a narrowly scoped permission set."""
    normalized_source = str(source or "").strip()
    normalized_reason = str(reason or "").strip()
    if isinstance(permissions, str):
        raise ValueError("System actor permissions must be an iterable of permission codes, not a string.")
    try:
        normalized_permissions = frozenset(
            str(permission).strip()
            for permission in permissions
            if str(permission).strip()
        )
    except TypeError as exc:
        raise ValueError("System actor permissions must be an iterable of permission codes.") from exc

    if not normalized_source or len(normalized_source) > 128:
        raise ValueError("A system actor source between 1 and 128 characters is required.")
    if not normalized_reason or len(normalized_reason) > 500:
        raise ValueError("A system actor reason between 1 and 500 characters is required.")
    if not normalized_permissions:
        raise ValueError("A system actor must be granted at least one explicit permission.")

    return SystemActor(
        source=normalized_source,
        reason=normalized_reason,
        permissions=normalized_permissions,
        _seal=_SYSTEM_ACTOR_SEAL,
    )


def is_system_actor(actor: object, permission: str | None = None) -> bool:
    """Return whether actor is a genuine system identity with the given grant."""
    if not isinstance(actor, SystemActor) or actor._seal is not _SYSTEM_ACTOR_SEAL:
        return False
    return permission is None or permission in actor.permissions
