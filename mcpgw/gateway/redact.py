"""Araç cevaplarındaki hassas verinin (PII) maskelenmesi.

İki katman:
  1. Alan adı: phone, email, iban, tckn, card_number, password ... -> değer tamamen maskelenir
  2. Değer deseni: tüm string'lerde email, +ülke kodlu ya da TR mobil telefon, TR IBAN,
     Luhn'dan geçen kart numarası, checksum'ı tutan TCKN aranır

structuredContent varsa önce o maskelenir ve text bloğu ondan yeniden üretilir; böylece
iki temsil birbiriyle tutarlı kalır. Sadece metin varsa desenler metne uygulanır.
Üretimde bunun yerine Presidio gibi bir NER tabanlı tespit eklenebilir; arayüz aynı kalır.
"""

import json
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

_KEYS = {
    "email": "email", "email_address": "email",
    "phone": "phone", "phone_number": "phone", "mobile": "phone", "msisdn": "phone",
    "iban": "iban", "card_number": "card", "pan": "card",
    "tckn": "national_id", "national_id": "national_id", "ssn": "national_id",
    "password": "secret", "secret": "secret", "api_key": "secret", "access_token": "secret",
}


def _luhn(s: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", s)]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _tckn(s: str) -> bool:
    d = [int(x) for x in s]
    if len(d) != 11 or d[0] == 0:
        return False
    return (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


_PATTERNS: list[tuple[str, re.Pattern, Callable[[str], bool] | None]] = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), None),
    ("iban", re.compile(r"\bTR\d{2}(?:\s?\d{4}){5}\s?\d{2}\b"), None),
    ("card", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), _luhn),
    # parantezli alan kodunu destekler ama sondaki ')' karakterini yutmaz
    ("phone", re.compile(r"\+\d{1,3}(?:[\s.-]?(?:\(\d{2,4}\)|\d{2,4})){2,5}"), None),
    ("phone", re.compile(r"\b0?5\d{2}[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}\b"), None),
    ("national_id", re.compile(r"\b[1-9]\d{10}\b"), _tckn),
]


def _mask(kind: str) -> str:
    return f"[REDACTED:{kind}]"


def redact_text(text: str, counts: Counter) -> str:
    for kind, pat, check in _PATTERNS:
        def repl(m: re.Match, kind=kind, check=check) -> str:
            if check and not check(m.group(0)):
                return m.group(0)
            counts[kind] += 1
            return _mask(kind)
        text = pat.sub(repl, text)
    return text


def redact_value(v: Any, counts: Counter) -> Any:
    if isinstance(v, dict):
        out = {}
        for k, val in v.items():
            kind = _KEYS.get(k.lower())
            if kind and isinstance(val, (str, int, float)) and val not in ("", 0):
                counts[kind] += 1
                out[k] = _mask(kind)
            else:
                out[k] = redact_value(val, counts)
        return out
    if isinstance(v, list):
        return [redact_value(x, counts) for x in v]
    if isinstance(v, str):
        return redact_text(v, counts)
    return v


def redact_result(result: dict) -> tuple[dict, Counter]:
    counts: Counter = Counter()
    out = dict(result)
    if isinstance(result.get("structuredContent"), dict):
        sc = redact_value(result["structuredContent"], counts)
        out["structuredContent"] = sc
        out["content"] = [{"type": "text", "text": json.dumps(sc, ensure_ascii=False, indent=2)}]
    else:
        out["content"] = [
            {**c, "text": redact_text(c["text"], counts)} if c.get("type") == "text" else c
            for c in result.get("content", [])
        ]
    if counts:
        out["_meta"] = {**result.get("_meta", {}), "io.mcpgw/redactions": dict(counts)}
    return out, counts
