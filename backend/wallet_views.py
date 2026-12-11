"""Wallets as the frontend sees them (lib/types.ts Wallet, WalletTxn).

Shared by the wallet routes and Joe. Read only: money moves through
common.wallet_txn and finance.py. Never imports from routes/ or assistant/.
"""
import rider_fee
from common import money, utcnow
from db import query, query_one
from serializers import iso


def txn_json(row: dict) -> dict:
    out = {
        "id": row["id"],
        "label": row["label"],
        "amount": money(row["amount"]),
        "type": row["type"],
        "at": iso(row["created_at"]),
        "kind": row["kind"],
        "ref": row["ref"],
        "createdAt": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def wallet_json(user_id: str) -> dict:
    wallet = query_one("SELECT balance FROM wallets WHERE user_id = %s", (user_id,))
    txns = query(
        "SELECT * FROM wallet_transactions WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT 200", (user_id,)
    )
    balance = wallet["balance"] if wallet else 0
    # Rider fees this wallet guarantees for delivery orders (no money moved; it just can't be spent).
    held = rider_fee.reserved(query_one, user_id, utcnow())
    return {"userId": user_id, "balance": money(balance) if wallet else 0, "riderFeeHeld": money(held),
            "available": money(max(0, balance - held)), "txns": [txn_json(t) for t in txns]}
