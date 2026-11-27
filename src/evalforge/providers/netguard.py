"""Outbound URL guard for provider requests (SSRF mitigation).

Provider URLs are user-configurable, so in server mode they could be aimed at internal
services. Rules:

* Only ``http``/``https`` schemes.
* Link-local and cloud-metadata addresses (169.254.0.0/16, fe80::/10, fd00:ec2::254)
  are always blocked: no legitimate model provider lives there.
* Loopback and private networks are allowed by default because local providers
  (Ollama, vLLM, your own app) usually run there. Set
  ``EVALFORGE_PROVIDER_ALLOW_PRIVATE_NETWORKS=false`` on shared servers to block them.

Limitation: the check resolves the hostname before the request; a DNS-rebinding attacker
controlling a resolver could still race it. Run shared servers with egress filtering.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlsplit

from evalforge.errors import ConfigurationError

_ALWAYS_BLOCKED = [
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fd00:ec2::254/128"),
    ipaddress.ip_network("0.0.0.0/8"),
]


def _allow_private() -> bool:
    return os.environ.get("EVALFORGE_PROVIDER_ALLOW_PRIVATE_NETWORKS", "true").lower() not in {
        "0",
        "false",
        "no",
    }


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise ConfigurationError(f"provider URL must use http or https, got '{parts.scheme}'")
    host = parts.hostname
    if not host:
        raise ConfigurationError("provider URL has no host")
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror:
        return  # unresolvable: the request itself will fail with a clear transport error
    allow_private = _allow_private()
    for info in infos:
        addr = ipaddress.ip_address(info[4][0])
        if any(addr in net for net in _ALWAYS_BLOCKED):
            raise ConfigurationError(f"provider URL resolves to a blocked address ({addr})")
        if not allow_private and (addr.is_private or addr.is_loopback or addr.is_reserved):
            raise ConfigurationError(
                f"provider URL resolves to a private address ({addr}); private networks are "
                "disabled by EVALFORGE_PROVIDER_ALLOW_PRIVATE_NETWORKS=false"
            )
