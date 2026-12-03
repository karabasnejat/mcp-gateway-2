"""ABAC değerlendirmesi: (çağıran, sunucu, araç) -> izin / ret + gerekçe.

Varsayılan KAPALIDIR: politikada allow listesi yoksa yalnızca sunucunun owner_team üyeleri erişir.

Etkin kural seti:
  allow = araç override'ı allow verdiyse o, yoksa sunucunun allow'u (None = yalnızca owner_team)
  deny  = sunucu deny + araç deny (deny'lar birikir; override ile gevşetilemez)
Sıra: deny eşleşirse ret -> allow None ise izin -> bir allow kuralı eşleşirse izin -> ret.
"""

from dataclasses import dataclass

from mcpgw.common import settings
from mcpgw.common.models import Policy, RateLimit, Redaction, Rule
from mcpgw.gateway.auth import Caller


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def _matches(rule: Rule, c: Caller) -> bool:
    if rule.actor_types is not None and c.actor_type not in rule.actor_types:
        return False
    if rule.groups is not None and not set(rule.groups) & set(c.groups):
        return False
    if rule.subjects is not None and c.sub not in rule.subjects:
        return False
    if rule.has_obo is not None and bool(c.obo) != rule.has_obo:
        return False
    if rule.has_app is not None and bool(c.app) != rule.has_app:
        return False
    return True


def _describe(rule: Rule) -> str:
    return ",".join(f"{k}={v}" for k, v in rule.model_dump(exclude_none=True).items()) or "*"


def authorize(policy: Policy, tool: str, c: Caller, owner_team: str = "") -> Decision:
    tp = policy.tools.get(tool)
    for rule in [*policy.deny, *(tp.deny if tp else [])]:
        if _matches(rule, c):
            return Decision(False, f"denied by rule [{_describe(rule)}]")
    allow = tp.allow if tp and tp.allow is not None else policy.allow
    scope = "tool" if tp and tp.allow is not None else "server"
    if allow is None:
        # Varsayılan: kapalı. Açık bir allow listesi yoksa sunucuyu yalnızca sahibi ekip kullanabilir.
        if owner_team and owner_team in c.groups:
            return Decision(True, f"default: member of owner team '{owner_team}'")
        return Decision(False, f"default: owner team '{owner_team or '(none)'}' only")
    for rule in allow:
        if _matches(rule, c):
            return Decision(True, f"{scope} rule [{_describe(rule)}]")
    return Decision(False, f"no {scope}-level allow rule matched")


def rate_limit_for(policy: Policy, tool: str) -> tuple[str, RateLimit]:
    """(bucket kapsamı, limit). Araç limiti varsa araç başına ayrı bucket."""
    tp = policy.tools.get(tool)
    if tp and tp.rate_limit:
        return tool, tp.rate_limit
    if policy.rate_limit:
        return "*", policy.rate_limit
    return "*", RateLimit(requests_per_minute=settings.GW_DEFAULT_RPM)


def redaction_for(policy: Policy, tool: str, c: Caller) -> bool:
    tp = policy.tools.get(tool)
    r: Redaction = tp.redaction if tp and tp.redaction else policy.redaction
    return r.enabled and not set(r.exempt_groups) & set(c.groups)
