"""Zaten MCP konuşan sunuculardan (native / 3P) araç çıkarımı: listTools sonucu -> ToolDraft.

Bu araçların açıklamalarını sahibi ekip yazmıştır; LLM ile yeniden yazılmaz, olduğu gibi alınır
(kaynak: 'upstream'). Gateway bu araçlar için sanal bir proxy sunucusu sunar.
"""

from mcpgw.crawler.drafts import ToolDraft, looks_mutating


def drafts_from_mcp(tools: list[dict]) -> list[ToolDraft]:
    return [ToolDraft(
        name=t["name"],
        source_doc=t.get("description", ""),
        input_schema=t.get("input_schema") or {"type": "object", "properties": {}},
        binding={"tool": t["name"], "timeout": 30},
        mutating=looks_mutating(t["name"]),
        output_hint=t.get("output_schema") or {},
    ) for t in tools]
