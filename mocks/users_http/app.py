"""Mock 'users' servisi: düz bir REST API, MCP'den haberi yok.

Gateway bu servisi hiç değiştirmeden MCP aracı olarak sunar ("APIs as tools").
Cevaplarda bilerek PII (email, telefon) var: Faz 3'te redaction ile maskelenecek.
FastAPI'nin ürettiği /openapi.json Faz 2'de crawler'ın kaynağı olacak.
"""

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

app = FastAPI(title="users-service", version="1.0.0")

_USERS: dict[str, dict] = {
    "u-1001": {"id": "u-1001", "name": "Ayşe Yılmaz", "email": "ayse@example.com",
               "phone": "+90 532 111 22 33", "city": "Istanbul", "tier": "gold", "notes": []},
    "u-1002": {"id": "u-1002", "name": "Mehmet Demir", "email": "mehmet@example.com",
               "phone": "+90 533 444 55 66", "city": "Ankara", "tier": "silver", "notes": []},
    "u-1003": {"id": "u-1003", "name": "Zeynep Kaya", "email": "zeynep@example.com",
               "phone": "+90 535 777 88 99", "city": "Istanbul", "tier": "bronze", "notes": []},
}

# Gateway'in kimliği upstream'e taşıdığını doğrulamak için son çağıranı saklarız.
_last_caller: dict = {}


@app.middleware("http")
async def capture_identity(request: Request, call_next):
    if request.url.path.startswith("/users"):  # crawler'ın /openapi.json isteği kaydı ezmesin
        _last_caller.clear()
        _last_caller.update({k: v for k, v in request.headers.items() if k.startswith("x-") or k == "traceparent"})
    return await call_next(request)


@app.get("/users/{user_id}", summary="Get a user by id", operation_id="get_user")
def get_user(user_id: str) -> dict:
    """Returns the full profile of a single user."""
    user = _USERS.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail=f"user {user_id} not found")
    return user


@app.get("/users", summary="Search users", operation_id="search_users")
def search_users(city: str | None = Query(None, description="Filter by city"),
                 limit: int = Query(10, ge=1, le=100, description="Max results")) -> dict:
    """Lists users, optionally filtered by city."""
    items = [u for u in _USERS.values() if city is None or u["city"].lower() == city.lower()]
    return {"total": len(items), "items": items[:limit]}


class NoteIn(BaseModel):
    note: str


@app.post("/users/{user_id}/notes", summary="Add a note to a user", operation_id="add_note")
def add_note(user_id: str, body: NoteIn) -> dict:
    """Appends a free-text support note to the user's profile."""
    user = _USERS.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail=f"user {user_id} not found")
    user["notes"].append(body.note)
    return {"ok": True, "user_id": user_id, "notes": user["notes"]}


@app.get("/debug/last-caller", include_in_schema=False)
def last_caller() -> dict:
    return _last_caller


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}
