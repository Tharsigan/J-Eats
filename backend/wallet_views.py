"""Wallets as the frontend sees them (lib/types.ts Wallet, WalletTxn).

Shared by the wallet routes and Joe. Read only: money moves through
common.wallet_txn and finance.py. Never imports from routes/ or assistant/.
"""
from common import money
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
    return {"userId": user_id, "balance": money(wallet["balance"]) if wallet else 0, "txns": [txn_json(t) for t in txns]}
