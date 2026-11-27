"""Turn a test case + model configuration into provider messages.

Templates use ``{{input.<field>}}`` and ``{{context}}`` placeholders, filled by plain
string substitution. ``expected_output`` is deliberately NOT available to templates so a
reference answer can never leak into the prompt.
"""

from __future__ import annotations

import json
import re
from typing import Any

from evalforge.core.models import Message, ModelConfig, TestCase
from evalforge.errors import ConfigurationError

_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z_][\w.]*)\s*\}\}")


def _lookup(case: TestCase, path: str) -> Any:
    if path == "context":
        return "\n\n".join(case.context)
    if path == "case_id":
        return case.id
    root, _, rest = path.partition(".")
    if root == "input":
        node: Any = case.input
    elif root == "metadata":
        node = case.metadata
    else:
        raise ConfigurationError(f"unknown template variable '{{{{{path}}}}}'")
    for part in rest.split(".") if rest else []:
        if not isinstance(node, dict) or part not in node:
            raise ConfigurationError(f"case '{case.id}' has no field '{path}' required by template")
        node = node[part]
    return node


def render_template(template: str, case: TestCase) -> str:
    def sub(match: re.Match[str]) -> str:
        value = _lookup(case, match.group(1))
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    return _PLACEHOLDER.sub(sub, template)


def build_messages(case: TestCase, model: ModelConfig) -> list[Message]:
    messages: list[Message] = []
    system = model.system_prompt
    if case.input.get("system"):
        system = (system + "\n\n" if system else "") + str(case.input["system"])
    if system:
        messages.append(Message(role="system", content=render_template(system, case)))

    raw_messages = case.input.get("messages")
    if isinstance(raw_messages, list) and raw_messages:
        for raw in raw_messages:
            if not isinstance(raw, dict) or "content" not in raw:
                raise ConfigurationError(f"case '{case.id}': invalid message {raw!r}")
            role = raw.get("role", "user")
            if role not in {"user", "assistant", "system", "tool"}:
                raise ConfigurationError(f"case '{case.id}': invalid role '{role}'")
            messages.append(Message(role=role, content=str(raw["content"])))
        return messages

    template = model.prompt_template
    if template == "{{input.prompt}}" and "prompt" not in case.input:
        # Structured input without a template: send it as JSON rather than failing.
        content = json.dumps(case.input, ensure_ascii=False)
    else:
        content = render_template(template, case)
    messages.append(Message(role="user", content=content))
    return messages
