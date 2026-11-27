"""Shared CLI state, output helpers and exit codes."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import typer
from rich.console import Console

from evalforge.errors import (
    AuthorizationError,
    ConfigurationError,
    DatasetValidationError,
    EvalForgeError,
    NotFoundError,
)
from evalforge.sdk.config import ProjectConfig, find_config, load_config
from evalforge.utils.redact import redact_mapping, redact_text


class Exit:
    OK = 0
    CHECK_FAILED = 1  # quality gate, regression or security threshold not met
    USAGE = 2  # bad arguments / configuration / invalid dataset
    RUNTIME = 3  # unexpected failure


@dataclass
class State:
    config_path: Path | None = None
    home: Path | None = None
    json_mode: bool = False
    verbose: bool = False
    _config: ProjectConfig | None = None
    _config_loaded: bool = False

    @property
    def out(self) -> Console:
        # In JSON mode stdout carries only the JSON document; humans read stderr.
        return Console(stderr=self.json_mode, highlight=False, soft_wrap=True)

    @property
    def err(self) -> Console:
        return Console(stderr=True, highlight=False, soft_wrap=True)

    def config(self, required: bool = False) -> ProjectConfig | None:
        if not self._config_loaded:
            path = self.config_path or find_config()
            if path is not None:
                self._config = load_config(path)
            self._config_loaded = True
        if required and self._config is None:
            raise ConfigurationError("No evalforge.yaml found. Run `evalforge init` first.")
        return self._config

    def forge(self, project: str | None = None, *, sync: bool = True):  # type: ignore[no-untyped-def]
        from evalforge.sdk.local import LocalEvalForge

        cfg = self.config()
        name = project or (cfg.project if cfg else None)
        if not name:
            raise ConfigurationError(
                "No project given. Use --project or run `evalforge init` to create evalforge.yaml."
            )
        forge = LocalEvalForge(name, home=self.home)
        if cfg is not None and sync and cfg.project == forge.project:
            forge.apply_config(cfg)
        return forge

    def emit(
        self, data: Any, human: Callable[[], None] | None = None, *, redact: bool = True
    ) -> None:
        """Print JSON (JSON mode) or run the human renderer.

        Output is secret-redacted by default; only commands whose purpose is to reveal a
        freshly created credential once (``apikey create``) pass ``redact=False``.
        """
        if self.json_mode:
            body = _jsonable(data)
            sys.stdout.write(
                json.dumps(redact_mapping(body) if redact else body, indent=2, default=str)
            )
            sys.stdout.write("\n")
        elif human is not None:
            human()


def _jsonable(data: Any) -> Any:
    if hasattr(data, "model_dump"):
        return data.model_dump(mode="json")
    if isinstance(data, dict):
        return {k: _jsonable(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_jsonable(v) for v in data]
    return data


def get_state(ctx: typer.Context) -> State:
    obj = ctx.find_root().obj
    if not isinstance(obj, State):
        obj = State()
        ctx.find_root().obj = obj
    return obj


def fail(state: State, message: str, code: int) -> NoReturn:
    message = redact_text(message)
    if state.json_mode:
        sys.stdout.write(json.dumps({"ok": False, "error": message, "exit_code": code}) + "\n")
    else:
        state.err.print(f"[bold red]error:[/] {message}")
    raise typer.Exit(code)


@contextmanager
def handle_errors(state: State) -> Iterator[None]:
    try:
        yield
    except typer.Exit:
        raise
    except (ConfigurationError, DatasetValidationError, NotFoundError) as exc:
        fail(state, str(exc), Exit.USAGE)
    except AuthorizationError as exc:
        fail(state, str(exc), Exit.USAGE)
    except EvalForgeError as exc:
        fail(state, str(exc), Exit.RUNTIME)
    except KeyboardInterrupt:
        fail(state, "interrupted", Exit.RUNTIME)
    except Exception as exc:
        if state.verbose:
            state.err.print_exception()
        fail(state, f"unexpected {type(exc).__name__}: {exc}", Exit.RUNTIME)
