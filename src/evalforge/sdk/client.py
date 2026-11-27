"""The ``EvalForge`` entry point: local mode by default, remote when a server is configured.

* ``EvalForge(project="app")`` -> local mode (SQLite under ``.evalforge/``).
* ``EvalForge(project="app", api_key=..., base_url="https://evalforge.internal")`` -> remote.
  ``base_url`` falls back to ``EVALFORGE_API_URL``.
"""

from __future__ import annotations

import os
from typing import Any

from evalforge.errors import ConfigurationError
from evalforge.sdk.local import LocalEvalForge
from evalforge.sdk.remote import RemoteEvalForge


def EvalForge(
    project: str,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    **local_options: Any,
) -> LocalEvalForge | RemoteEvalForge:
    url = base_url or os.environ.get("EVALFORGE_API_URL")
    if api_key or url:
        key = api_key or os.environ.get("EVALFORGE_API_KEY")
        if not url:
            raise ConfigurationError(
                "api_key given but no server URL: pass base_url=... or set EVALFORGE_API_URL. "
                "Omit api_key to use local mode."
            )
        if not key:
            raise ConfigurationError("remote mode needs api_key=... or EVALFORGE_API_KEY")
        return RemoteEvalForge(project, api_key=key, base_url=url)
    return LocalEvalForge(project, **local_options)
