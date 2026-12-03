"""Mock 'customer-management' servisi (Customer Platform ekibi): düz bir REST API.

MCP'den habersizdir; AutoCrawler /openapi.json'dan araçları çıkarır, gateway Muttley üzerinden çağırır.
Cevaplarda bilerek PII var (TCKN, telefon, e-posta, IBAN): gateway'in DLP/redaction katmanı maskeler.
Müşteri verileri tamamen sentetiktir.
"""

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

app = FastAPI(title="customer-management", version="1.0.0",
              description="Customer profile, segment and account service of Customer Platform.")

_CUSTOMERS: dict[str, dict] = {
    "C001": {"customer_id": "C001", "name": "Ayşe Yılmaz", "segment": "Private", "city": "Istanbul",
             "branch": "Levent", "national_id": "10000000146", "phone": "+90 532 111 22 33",
             "email": "ayse.yilmaz@example.com", "customer_since": "2012-05-03", "risk_flag": False, "notes": []},
    "C002": {"customer_id": "C002", "name": "Mehmet Demir", "segment": "Retail", "city": "Ankara",
             "branch": "Kızılay", "national_id": "10000000078", "phone": "+90 533 444 55 66",
             "email": "mehmet.demir@example.com", "customer_since": "2018-11-21", "risk_flag": True, "notes": []},
    "C003": {"customer_id": "C003", "name": "Zeynep Kaya", "segment": "SME", "city": "Istanbul",
             "branch": "Kadıköy", "national_id": "10000000214", "phone": "+90 535 777 88 99",
             "email": "zeynep.kaya@example.com", "customer_since": "2021-02-14", "risk_flag": False, "notes": []},
}
_ACCOUNTS: dict[str, list[dict]] = {
    "C001": [{"account_id": "A-1001", "type": "Vadesiz TL", "iban": "TR33 0006 1005 1978 6457 8413 26",
              "balance": {"amount": 184250.75, "currency": "TRY"}},
             {"account_id": "A-1002", "type": "Vadeli USD", "iban": "TR68 0006 1005 1978 6457 8419 11",
              "balance": {"amount": 12400.0, "currency": "USD"}}],
    "C002": [{"account_id": "A-2001", "type": "Vadesiz TL", "iban": "TR45 0006 1005 1978 6457 8420 07",
              "balance": {"amount": 3150.2, "currency": "TRY"}}],
    "C003": [{"account_id": "A-3001", "type": "Ticari TL", "iban": "TR12 0006 1005 1978 6457 8421 55",
              "balance": {"amount": 542900.0, "currency": "TRY"}}],
}

_last_caller: dict = {}


@app.middleware("http")
async def capture_identity(request: Request, call_next):
    if request.url.path.startswith("/customers"):
        _last_caller.clear()
        _last_caller.update({k: v for k, v in request.headers.items()
                             if k.startswith(("x-", "rpc-")) or k == "traceparent"})
    return await call_next(request)


def _get(customer_id: str) -> dict:
    c = _CUSTOMERS.get(customer_id)
    if not c:
        raise HTTPException(status_code=404, detail=f"customer {customer_id} not found")
    return c


@app.get("/customers/{customer_id}", summary="Retrieve customer profile", operation_id="get_customer_profile")
def get_customer_profile(customer_id: str) -> dict:
    """Returns the profile of one customer: name, segment, branch, contact details and risk flag."""
    return _get(customer_id)


@app.get("/customers", summary="Search customers", operation_id="search_customers")
def search_customers(segment: str | None = Query(None, description="Retail, Private or SME"),
                     city: str | None = Query(None, description="Filter by city"),
                     limit: int = Query(10, ge=1, le=100, description="Max results")) -> dict:
    """Lists customers, optionally filtered by segment and city."""
    items = [c for c in _CUSTOMERS.values()
             if (not segment or c["segment"].lower() == segment.lower())
             and (not city or c["city"].lower() == city.lower())]
    return {"total": len(items), "items": items[:limit]}


@app.get("/customers/{customer_id}/accounts", summary="List customer accounts", operation_id="list_accounts")
def list_accounts(customer_id: str) -> dict:
    """Returns the deposit accounts of a customer with IBAN, type and balance."""
    _get(customer_id)
    return {"customer_id": customer_id, "accounts": _ACCOUNTS.get(customer_id, [])}


class NoteIn(BaseModel):
    note: str


@app.post("/customers/{customer_id}/notes", summary="Add a note to a customer", operation_id="add_customer_note")
def add_customer_note(customer_id: str, body: NoteIn) -> dict:
    """Appends a relationship-manager note to the customer record."""
    c = _get(customer_id)
    c["notes"].append(body.note)
    return {"ok": True, "customer_id": customer_id, "notes": c["notes"]}


# Henüz servis kataloğundaki (IDL registry) OpenAPI'ye girmemiş yeni operasyonlar. Crawler bunları görmez;
# ekip portalın Otomatik keşif sayfasında taslak bir OpenAPI belgesinden ya da Araç oluşturucudan ekler.
_CARDS = {
    "C001": [{"card_id": "K-1", "type": "credit", "card_number": "4543 6000 0000 0006", "limit": 150000, "status": "active"}],
    "C002": [{"card_id": "K-2", "type": "debit", "card_number": "5400 0000 0000 0005", "limit": 0, "status": "active"}],
    "C003": [],
}


@app.get("/customers/{customer_id}/cards", include_in_schema=False)
def list_customer_cards(customer_id: str) -> dict:
    _get(customer_id)
    return {"customer_id": customer_id, "cards": _CARDS.get(customer_id, [])}


@app.get("/branches", include_in_schema=False)
def list_branches(city: str | None = None) -> dict:
    items = [{"branch": "Levent", "city": "Istanbul"}, {"branch": "Kadıköy", "city": "Istanbul"},
             {"branch": "Kızılay", "city": "Ankara"}]
    return {"items": [b for b in items if not city or b["city"].lower() == city.lower()]}


@app.get("/debug/last-caller", include_in_schema=False)
def last_caller() -> dict:
    return _last_caller


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}
