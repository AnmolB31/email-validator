"""One place to build DNS resolvers, so every lookup behaves the same way.

* EDNS0 with a 1232-byte UDP buffer (the DNS Flag Day 2020 recommendation):
  large answers — long SPF/TXT sets, DKIM keys — fit in one UDP packet instead
  of being truncated and retried over TCP, which many networks block.
* DNS_NAMESERVERS lets production use a dedicated recursive resolver (e.g. a
  local Unbound). Spamhaus also refuses queries arriving via public resolvers.
"""

from __future__ import annotations

import dns.resolver

from app.config import get_settings

EDNS_PAYLOAD = 1232


def make_resolver(timeout: float | None = None) -> dns.resolver.Resolver:
    settings = get_settings()
    servers = [s.strip() for s in (settings.dns_nameservers or "").split(",") if s.strip()]
    resolver = dns.resolver.Resolver(configure=not servers)
    if servers:
        resolver.nameservers = servers
    resolver.use_edns(0, 0, EDNS_PAYLOAD)
    seconds = timeout if timeout is not None else settings.dns_timeout_seconds
    resolver.timeout = seconds
    resolver.lifetime = seconds
    return resolver
