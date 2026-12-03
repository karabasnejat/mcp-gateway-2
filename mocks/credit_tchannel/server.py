"""Mock 'credit-management' servisi: Thrift IDL'li, TChannel konuşan bir backend.

MCP'den habersizdir. Gateway bu servise Muttley (service mesh) üzerinden, IDL'den türettiği
Thrift binary baytlarıyla TChannel çağrısı yapar.

    python -m mocks.credit_tchannel.server [--port 8104]
"""

import argparse
import asyncio
import itertools
import logging
from pathlib import Path

from mcpgw.common.thrift import ThriftAppError, ThriftIDL, serve

ROOT = Path(__file__).resolve().parents[2]
IDL = ThriftIDL((ROOT / "idl/thrift/credit/credit.thrift").read_text(encoding="utf-8"))
SERVICE_NAME = "credit-management"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s credit-tchannel: %(message)s")
log = logging.getLogger("credit")


def _m(amount: int) -> dict:
    return {"amountMinor": amount, "currency": "TRY"}


_CUSTOMERS = {
    "C001": {"name": "Ayşe Yılmaz", "score": 1620, "band": "LOW"},
    "C002": {"name": "Mehmet Demir", "score": 1185, "band": "MEDIUM"},
    "C003": {"name": "Zeynep Kaya", "score": 890, "band": "HIGH"},
}
_LOANS = {
    "C001": [
        {"loanId": "L-10021", "product": "MORTGAGE", "principal": _m(450_000_000), "outstanding": _m(312_450_000),
         "status": "ACTIVE", "openedAt": "2023-04-12", "daysPastDue": 0},
        {"loanId": "L-10022", "product": "CREDIT_CARD", "principal": _m(8_000_000), "outstanding": _m(1_245_000),
         "status": "ACTIVE", "openedAt": "2021-09-01", "daysPastDue": 0},
    ],
    "C002": [
        {"loanId": "L-20011", "product": "AUTO", "principal": _m(95_000_000), "outstanding": _m(0),
         "status": "CLOSED", "openedAt": "2020-02-20"},
        {"loanId": "L-20012", "product": "CONSUMER", "principal": _m(12_000_000), "outstanding": _m(4_800_000),
         "status": "OVERDUE", "openedAt": "2024-06-15", "daysPastDue": 37},
    ],
    "C003": [],
}
_apps = itertools.count(5001)
last_headers: dict[str, str] = {}


def _customer(cid: str) -> dict:
    c = _CUSTOMERS.get(cid)
    if c is None:
        raise ThriftAppError("notFound", {"message": f"customer {cid} not found"})
    return c


async def get_credit_history(args: dict, headers: dict) -> dict:
    c = _customer(args["customerId"])
    loans = _LOANS[args["customerId"]]
    total = sum(x["outstanding"]["amountMinor"] for x in loans)
    return {"customerId": args["customerId"], "customerName": c["name"], "records": loans,
            "totalOutstanding": _m(total), "monthsCovered": args.get("months") or 36}


async def get_credit_score(args: dict, headers: dict) -> dict:
    c = _customer(args["customerId"])
    return {"customerId": args["customerId"], "score": c["score"], "band": c["band"], "bureau": "KKB",
            "updatedAt": "2026-11-30T08:00:00Z"}


async def list_loans(args: dict, headers: dict) -> dict:
    _customer(args["customerId"])
    loans = [x for x in _LOANS[args["customerId"]] if not args.get("status") or x["status"] == args["status"]]
    return {"customerId": args["customerId"], "loans": loans, "total": len(loans)}


async def submit_loan_application(args: dict, headers: dict) -> dict:
    _customer(args["customerId"])
    if not 3 <= args["termMonths"] <= 120:
        raise ThriftAppError("invalid", {"message": "termMonths must be between 3 and 120"})
    return {"applicationId": f"APP-{next(_apps)}", "customerId": args["customerId"], "amount": args["amount"],
            "termMonths": args["termMonths"], "status": "RECEIVED"}


HANDLERS = {"getCreditHistory": get_credit_history, "getCreditScore": get_credit_score,
            "listLoans": list_loans, "submitLoanApplication": submit_loan_application}


def _remember(method: str, headers: dict[str, str]) -> None:
    last_headers.clear()
    last_headers.update(headers)
    log.info("%s caller=%s via=%s", method, headers.get("x-caller-sub"), headers.get("rpc-caller", "-"))


async def main(port: int) -> None:
    server = await serve("0.0.0.0", port, IDL, "CreditService", HANDLERS, service_name=SERVICE_NAME,
                         on_call=_remember)
    log.info("CreditService (Thrift over TChannel) listening on :%d", port)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8104)
    asyncio.run(main(ap.parse_args().port))
