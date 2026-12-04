"""Mock 'cards-service' (Kart Platformu ekibi): ekibin kendi REST servisi.

Servis kataloğunda (IDL registry) YOKTUR. Kart ekibi bu servisi portaldan kendisi kaydeder
(Sunucu kaydet → REST, OpenAPI adresi). Sonra AutoCrawler /openapi.json'dan araçları çıkarır,
Muttley servisi registry'deki kayıttan öğrenir. Kart numaraları (PAN) yanıtta açık durur: gateway'in
DLP katmanı maskeler. Veriler sentetiktir.

    uvicorn mocks.cards_http.app:app --port 8105
"""

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

app = FastAPI(title="cards-service", version="2.3.0",
              description="Card inventory, limits, transactions and card blocking of the Cards Platform team.")

_CARDS: dict[str, dict] = {
    "K-1001": {"card_id": "K-1001", "customer_id": "C001", "product": "Axess Platinum", "type": "credit",
               "card_number": "4543 6000 0000 0006", "status": "active", "limit": 150000, "available": 98240.5,
               "expiry": "2029-08"},
    "K-1002": {"card_id": "K-1002", "customer_id": "C001", "product": "Akbank Debit", "type": "debit",
               "card_number": "5400 0000 0000 0005", "status": "active", "limit": 0, "available": 0, "expiry": "2028-02"},
    "K-2001": {"card_id": "K-2001", "customer_id": "C002", "product": "Wings", "type": "credit",
               "card_number": "4111 1111 1111 1111", "status": "active", "limit": 40000, "available": 1250.0,
               "expiry": "2027-11"},
    "K-3001": {"card_id": "K-3001", "customer_id": "C003", "product": "Axess Business", "type": "credit",
               "card_number": "5555 5555 5555 4444", "status": "blocked", "limit": 300000, "available": 300000,
               "expiry": "2030-01"},
}
_TX: dict[str, list[dict]] = {
    "K-1001": [{"tx_id": "T-91", "date": "2026-12-01", "merchant": "Migros", "amount": 1240.35, "currency": "TRY"},
               {"tx_id": "T-92", "date": "2026-12-02", "merchant": "THY", "amount": 8900.0, "currency": "TRY"},
               {"tx_id": "T-93", "date": "2026-12-03", "merchant": "Netflix", "amount": 229.99, "currency": "TRY"}],
    "K-2001": [{"tx_id": "T-71", "date": "2026-11-29", "merchant": "Teknosa", "amount": 38750.0, "currency": "TRY"}],
}
_last_caller: dict = {}


@app.middleware("http")
async def capture_identity(request: Request, call_next):
    if request.url.path.startswith(("/cards", "/customers")):
        _last_caller.clear()
        _last_caller.update({k: v for k, v in request.headers.items() if k.startswith(("x-", "rpc-")) or k == "traceparent"})
    return await call_next(request)


def _card(card_id: str) -> dict:
    c = _CARDS.get(card_id)
    if not c:
        raise HTTPException(404, f"card {card_id} not found")
    return c


@app.get("/customers/{customer_id}/cards", summary="List the cards of a customer", operation_id="list_cards")
def list_cards(customer_id: str, status: str | None = Query(None, description="active or blocked")) -> dict:
    """Returns every card of a customer: product, type, status, limit and available limit."""
    items = [c for c in _CARDS.values() if c["customer_id"] == customer_id and (not status or c["status"] == status)]
    return {"customer_id": customer_id, "total": len(items), "cards": items}


@app.get("/cards/{card_id}", summary="Get card details", operation_id="get_card")
def get_card(card_id: str) -> dict:
    """Returns one card with its product, status, limits and expiry."""
    return _card(card_id)


@app.get("/cards/{card_id}/transactions", summary="List card transactions", operation_id="list_card_transactions")
def list_card_transactions(card_id: str, limit: int = Query(20, ge=1, le=100, description="Max results")) -> dict:
    """Returns the latest transactions of a card, newest first."""
    _card(card_id)
    items = sorted(_TX.get(card_id, []), key=lambda t: t["date"], reverse=True)[:limit]
    return {"card_id": card_id, "total": len(items), "transactions": items}


class BlockIn(BaseModel):
    reason: str


@app.post("/cards/{card_id}/block", summary="Block a card", operation_id="block_card")
def block_card(card_id: str, body: BlockIn) -> dict:
    """Blocks a card immediately (lost, stolen or fraud). This changes data."""
    c = _card(card_id)
    c["status"] = "blocked"
    return {"ok": True, "card_id": card_id, "status": "blocked", "reason": body.reason}


@app.get("/debug/last-caller", include_in_schema=False)
def last_caller() -> dict:
    return _last_caller


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}
