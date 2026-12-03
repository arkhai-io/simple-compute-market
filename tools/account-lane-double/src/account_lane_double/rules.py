"""The double's programmed rules: refusals and transport faults a scenario installs.

A rule matches a call on its endpoint, ``route``. Two layers read the rules. The
transport-fault middleware asks ``fault_for`` before the app runs: an
*unavailable* rule, which covers every call, abandons the response, an account
service the caller cannot reach; a *drop after commit* rule lets the call act,
then abandons its response, as a revocation whose answer is lost. Each endpoint
asks ``refusal_for`` before it acts, so a refused call changes nothing; a refusal
answers its status with the OAuth error body. Both take the first matching rule
in install order, after any *unavailable* rule, so one call meets one rule, and
the layer that acts on it is the one that counts the match.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from lane_double_controls.middleware import Fault, FaultRequest
from lane_double_controls.models import ControlError, Refusal, Rule, RuleList, RuleView

#: Each endpoint's path and the name a rule's ``route`` matches.
ROUTES = {
    "/.well-known/oauth-authorization-server": "metadata",
    "/authorize": "authorize",
    "/device_authorization": "device_authorization",
    "/token": "token",
    "/writeback": "writeback",
    "/revoke": "revocation",
}
# The error codes the account service's endpoints answer with: OAuth's (RFC 6749
# §4.1.2.1 and §5.2, RFC 8628 §3.5, RFC 8707 §2, RFC 7009 §2.2.1) and the bearer
# token errors (RFC 6750 §3.1).
PUBLISHED_ERRORS = frozenset({
    "invalid_request", "invalid_client", "invalid_grant", "unauthorized_client",
    "unsupported_grant_type", "unsupported_response_type", "invalid_scope", "access_denied",
    "server_error", "temporarily_unavailable", "authorization_pending", "slow_down",
    "expired_token", "invalid_target", "unsupported_token_type", "invalid_token",
    "insufficient_scope",
})


@dataclass
class _Entry:
    rule: Rule
    matched: int = 0


class RuleBook:
    """The rules installed on the double, in install order, with their match counts."""

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}
        self._lock = threading.Lock()

    def install(self, rule: Rule) -> RuleView:
        rule.check_supported("account")
        route = rule.match.get("route")
        if route is not None and route not in ROUTES.values():
            raise ControlError(422, "invalid_request", f"the account double has no route {route}")
        if rule.refusal is not None and rule.refusal.code not in PUBLISHED_ERRORS:
            raise ControlError(422, "invalid_request",
                               f"{rule.refusal.code} is not an account service error code")
        with self._lock:
            if rule.rule_id in self._entries:
                raise ControlError(409, "rule_exists", f"rule {rule.rule_id} is installed")
            entry = self._entries[rule.rule_id] = _Entry(rule)
            return _view(entry)

    def listing(self) -> RuleList:
        with self._lock:
            return RuleList(rules=[_view(entry) for entry in self._entries.values()])

    def delete(self, rule_id: str) -> None:
        with self._lock:
            if self._entries.pop(rule_id, None) is None:
                raise ControlError(404, "rule_not_found", f"no rule {rule_id} is installed")

    def fault_for(self, request: FaultRequest) -> Fault | None:
        """The transport fault a call meets, counted against its rule, or ``None``."""

        with self._lock:
            entry = self._first(ROUTES.get(request.path))
            if entry is None or entry.rule.refusal is not None:
                return None
            entry.matched += 1
            return Fault.UNAVAILABLE if entry.rule.unavailable else Fault.DROP_AFTER_COMMIT

    def refusal_for(self, route: str) -> Refusal | None:
        """The refusal a call to ``route`` meets, counted against its rule, or ``None``."""

        with self._lock:
            entry = self._first(route)
            if entry is None or entry.rule.refusal is None:
                return None
            entry.matched += 1
            return entry.rule.refusal

    def _first(self, route: str | None) -> _Entry | None:
        entries = list(self._entries.values())
        for entry in [e for e in entries if e.rule.unavailable] + entries:
            wanted = entry.rule.match.get("route")
            if wanted is None or wanted == route:
                return entry
        return None


def _view(entry: _Entry) -> RuleView:
    return RuleView(rule=entry.rule, matched=entry.matched, waiting=0)


__all__ = ["PUBLISHED_ERRORS", "ROUTES", "RuleBook"]
