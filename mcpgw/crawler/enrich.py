"""Araç açıklamalarını ajan-dostu hale getirir.

IDL yorumları genelde insan geliştiriciye yazılır ("Returns a Trip"). Ajan için
ne zaman kullanılacağı, önemli girdiler ve yan etkiler gerekir. Uber bunu LLM ile
yapıyor ve sonucu sahibin onayına sunuyor (bizde Faz 5).

Modlar (CRAWLER_LLM env):
  auto (varsayılan)  Claude API'yi dene; kimlik bilgisi yoksa veya hata olursa şablona düş
  off                yalnızca şablon
Model: CRAWLER_LLM_MODEL (varsayılan claude-opus-5-5). Açıklama yalnızca IDL değiştiğinde
(source_hash) yeniden üretilir, bu yüzden çağrı sayısı araç sayısıyla sınırlıdır.
"""

import json
import logging
import os

from mcpgw.crawler.drafts import ToolDraft

log = logging.getLogger("crawler.enrich")

MODEL = os.environ.get("CRAWLER_LLM_MODEL", "claude-opus-5-5")
MODE = os.environ.get("CRAWLER_LLM", "auto").lower()
# Sunucu taraflı refusal fallback'ini destekleyen modeller
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"}

SYSTEM = """You write tool descriptions that an AI agent reads when deciding which tool to call.

Given an API operation (service, name, original doc comment, input JSON Schema, response shape), write
one description of 1-3 sentences, at most 350 characters, plain text, no markdown, no quotes around it:
- Say what it returns or does, in concrete terms (mention the most useful response fields).
- Say when to use it, if that is not obvious, and name the key inputs.
- If it changes state, say so plainly ("This modifies ..."), and mention notable side effects from the doc.
Do not invent behavior that the doc or schema does not support. Output only the description."""


class Enricher:
    def __init__(self) -> None:
        self._client = None
        self._llm_ok = MODE != "off"
        if self._llm_ok:
            try:
                import anthropic

                self._client = anthropic.Anthropic(max_retries=2, timeout=60)
            except Exception as e:  # noqa: BLE001 - kimlik bilgisi yoksa vb.
                self._disable(f"client init failed: {e}")

    @property
    def llm_available(self) -> bool:
        return self._llm_ok

    def _disable(self, why: str) -> None:
        if self._llm_ok:
            log.warning("LLM enrichment disabled, using templates (%s)", why)
        self._llm_ok = False

    def describe(self, service: dict, d: ToolDraft) -> tuple[str, str]:
        """(açıklama, kaynak) döner; kaynak 'llm:<model>' ya da 'template'."""
        if self._llm_ok:
            try:
                text = self._llm(service, d)
                if text:
                    return text, f"llm:{MODEL}"
            except Exception as e:  # noqa: BLE001
                import anthropic

                transient = (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError)
                if isinstance(e, transient):
                    # geçici: bu araç şablonla geçer, source_hash bir sonraki IDL değişikliğinde yeniden dener
                    log.warning("LLM enrichment failed for %s.%s: %s", service["name"], d.name, e)
                else:
                    # kimlik bilgisi yok, model erişimi yok, geçersiz istek ... -> tüm tur için kapat
                    self._disable(f"{type(e).__name__}: {str(e)[:120]}")
        return template_description(d), "template"

    def _llm(self, service: dict, d: ToolDraft) -> str | None:
        payload = {
            "service": service["name"], "service_description": service.get("description", ""),
            "tool_name": d.name, "protocol": service["kind"], "doc_comment": d.source_doc or "(none)",
            "modifies_state": d.mutating, "input_schema": d.input_schema, "response_shape": d.output_hint,
        }
        kwargs = dict(
            model=MODEL, max_tokens=4000, system=SYSTEM,
            output_config={"effort": "low"},  # kısa, iyi tanımlı bir yazım görevi
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=2)}],
        )
        if MODEL in _FALLBACK_MODELS:
            resp = self._client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            resp = self._client.messages.create(**kwargs)
        if resp.stop_reason == "refusal":
            log.warning("LLM declined to describe %s.%s; using template", service["name"], d.name)
            return None
        text = "".join(b.text for b in resp.content if b.type == "text").strip().strip('"')
        return text[:600] or None


def template_description(d: ToolDraft) -> str:
    base = d.source_doc.strip() or d.name.replace("_", " ").capitalize() + "."
    if base[-1] not in ".!?":
        base += "."
    req = d.input_schema.get("required", [])
    parts = [base]
    if req:
        parts.append(f"Required: {', '.join(req)}.")
    if d.mutating and "modif" not in base.lower() and "change" not in base.lower():
        parts.append("This modifies data.")
    return " ".join(parts)
