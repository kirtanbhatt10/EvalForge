"""API keys (stored as SHA-256 hashes) and audit events."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from evalforge.errors import NotFoundError
from evalforge.storage.db import Database
from evalforge.storage.models import APIKey, AuditEvent
from evalforge.utils.redact import redact_mapping

KEY_PREFIX = "efk_"


def hash_key(token: str) -> str:
    # Keys are 256-bit random values, so a fast hash is sufficient (no brute-force risk).
    return hashlib.sha256(token.encode()).hexdigest()


class Principal:
    """The authenticated caller and what they may access."""

    def __init__(self, name: str, scopes: list[str]) -> None:
        self.name = name
        self.scopes = scopes

    @property
    def is_admin(self) -> bool:
        return "admin" in self.scopes

    def project_ids(self) -> list[str] | None:
        """``None`` means unrestricted (admin)."""
        if self.is_admin:
            return None
        return [s.split(":", 1)[1] for s in self.scopes if s.startswith("project:")]

    def can_access(self, project_id: str) -> bool:
        allowed = self.project_ids()
        return allowed is None or project_id in allowed


class AccessService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create_key(self, name: str, scopes: list[str]) -> tuple[str, dict[str, Any]]:
        token = KEY_PREFIX + secrets.token_urlsafe(32)
        with self.db.session() as s:
            row = APIKey(name=name, prefix=token[:12], key_hash=hash_key(token), scopes=scopes)
            s.add(row)
            s.flush()
            return token, {
                "id": row.id,
                "name": name,
                "prefix": row.prefix,
                "scopes": scopes,
                "created_at": row.created_at,
            }

    def verify(self, token: str) -> Principal | None:
        if not token.startswith(KEY_PREFIX):
            return None
        digest = hash_key(token)
        with self.db.session() as s:
            row = s.scalar(select(APIKey).where(APIKey.prefix == token[:12]))
            if row is None or row.revoked or not hmac.compare_digest(row.key_hash, digest):
                return None
            row.last_used_at = datetime.now(UTC)
            return Principal(f"key:{row.name}", list(row.scopes or []))

    def list_keys(self) -> list[dict[str, Any]]:
        with self.db.session() as s:
            return [
                {
                    "id": k.id,
                    "name": k.name,
                    "prefix": k.prefix,
                    "scopes": k.scopes,
                    "revoked": k.revoked,
                    "created_at": k.created_at,
                    "last_used_at": k.last_used_at,
                }
                for k in s.scalars(select(APIKey).order_by(APIKey.created_at.desc()))
            ]

    def revoke(self, key_id: str) -> None:
        with self.db.session() as s:
            row = s.get(APIKey, key_id)
            if row is None:
                raise NotFoundError("api key not found")
            row.revoked = True

    def audit(
        self,
        actor: str,
        action: str,
        *,
        project_id: str | None = None,
        target: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.db.session() as s:
            s.add(
                AuditEvent(
                    actor=actor,
                    action=action,
                    project_id=project_id,
                    target=target,
                    details=redact_mapping(details or {}),
                )
            )

    def audit_events(self, project_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self.db.session() as s:
            q = select(AuditEvent)
            if project_id:
                q = q.where(AuditEvent.project_id == project_id)
            return [
                {
                    "id": e.id,
                    "actor": e.actor,
                    "action": e.action,
                    "project_id": e.project_id,
                    "target": e.target,
                    "details": e.details,
                    "created_at": e.created_at,
                }
                for e in s.scalars(q.order_by(AuditEvent.created_at.desc()).limit(limit))
            ]
