"""Mock 'document-management' native MCP sunucusu (Knowledge Platform ekibi), MCPFx ile yazılmış.

İç doküman arşivinde arama ve doküman okuma. Kendini kaydettirmez: MCPFx heartbeat metriği yayar,
AutoCrawler bulur, sahibi ekip açıp yayınlayana kadar kapalı kalır.

    python -m mocks.document_native.server [--port 8203]
"""

import argparse
import os
import re
from typing import Any

from mcp.server.mcpserver import Context

from mcpgw.mcpfx import MCPFxService, caller_of

fx = MCPFxService("document-management", owner_team="knowledge-team", tier=2,
                  description="Search and read internal policy, product and process documents.",
                  public_url=os.environ.get("DOCUMENT_NATIVE_URL"))

_DOCS = [
    {"doc_id": "DOC-101", "title": "Konut Kredisi Süreç Rehberi", "category": "process", "owner": "Credit Platform",
     "updated": "2026-10-02",
     "summary": "Mortgage application steps: appraisal, credit score check, approval limits and disbursement.",
     "body": "1. Collect appraisal report. 2. Check bureau score (minimum 1100). 3. Approval limits by branch "
             "tier. Escalation contact: kredi.operasyon@example.com."},
    {"doc_id": "DOC-102", "title": "Kredi Kartı Ürün Politikası", "category": "policy", "owner": "Cards",
     "updated": "2026-08-14",
     "summary": "Credit card limit policy, fee schedule and credit history requirements.",
     "body": "Limits depend on income and credit history. Customers with overdue loans over 30 days are not "
             "eligible for a limit increase."},
    {"doc_id": "DOC-103", "title": "KVKK Aydınlatma ve Veri Maskeleme Standardı", "category": "policy",
     "owner": "Data Protection", "updated": "2026-11-05",
     "summary": "Rules for personal data: national id, phone, e-mail and IBAN must be masked in AI tools.",
     "body": "AI assistants must never show TCKN, phone, e-mail or IBAN in clear text. Example of masked "
             "value: national id 10000000146 must appear masked."},
    {"doc_id": "DOC-104", "title": "Müşteri Segment Tanımları", "category": "product", "owner": "Customer Platform",
     "updated": "2026-06-30",
     "summary": "Definitions of Retail, Private and SME customer segments and their service models.",
     "body": "Private: assets over 1M TRY, dedicated relationship manager. SME: legal entity customers."},
]


def _tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[^a-zçğıöşü0-9]+", s.lower()) if len(t) > 2}


@fx.tool()
async def search_documents(query: str, category: str | None = None, limit: int = 5,
                           ctx: Context | None = None) -> dict[str, Any]:
    """Search internal documents (policies, product rules, process guides) by keywords.

    Optional category: policy, process or product. Returns titles and summaries, best match first.
    """
    q = _tokens(query)
    scored = []
    for d in _DOCS:
        if category and d["category"] != category:
            continue
        score = len(q & _tokens(d["title"] + " " + d["summary"] + " " + d["body"]))
        if score or not q:
            scored.append((score, d))
    scored.sort(key=lambda x: -x[0])
    items = [{k: d[k] for k in ("doc_id", "title", "category", "owner", "updated", "summary")} for _, d in scored]
    fx.log.info("search_documents q=%r caller=%s", query, caller_of(ctx))
    return {"total": len(items), "items": items[:limit], "served_for": caller_of(ctx)}


@fx.tool()
async def get_document(doc_id: str) -> dict[str, Any]:
    """Read one document by id (e.g. DOC-101): title, owner, last update and full text."""
    for d in _DOCS:
        if d["doc_id"] == doc_id:
            return d
    raise ValueError(f"document {doc_id} not found")


app = fx.app()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8203)
    fx.run(ap.parse_args().port)
