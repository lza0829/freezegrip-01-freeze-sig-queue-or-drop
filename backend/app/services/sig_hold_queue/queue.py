"""积压簿：挂起窗内按「积压待解冻」命运收下的信号。

一张积压簿只记本组信号。簿上每笔都有可抄录的码（HOLD-组-序号），
冻结期间状态为「积压」，解冻时由解冻手在同一事务内整批改为「已投递」。
积压簿永远不碰沉没井，沉没井也永远不碰积压簿。
"""
from __future__ import annotations

import sqlite3

from app.db import db, now, one, rows

STATUS_HELD = "积压"
STATUS_DELIVERED = "已投递"


def _next_seq(con: sqlite3.Connection, group_id: str) -> int:
    r = con.execute(
        "SELECT COALESCE(MAX(seq), 0) AS s FROM sig_hold_ledger WHERE group_id=?",
        (group_id,),
    ).fetchone()
    return int(r["s"]) + 1


def code_for(group_id: str, seq: int) -> str:
    return f"HOLD-{group_id}-{seq:04d}"


def enqueue(
    con: sqlite3.Connection,
    *,
    group_id: str,
    task_id: str,
    sig: str,
    source: str = "挂起信号口",
) -> dict:
    """收下一笔积压，返回簿上可抄录的一行。调用方负责事务边界。"""
    seq = _next_seq(con, group_id)
    code = code_for(group_id, seq)
    con.execute(
        """
        INSERT INTO sig_hold_ledger
          (code, seq, group_id, task_id, sig, status, source, enqueued_at, delivered_at)
        VALUES (?,?,?,?,?,?,?,?,NULL)
        """,
        (code, seq, group_id, task_id, sig, STATUS_HELD, source, now()),
    )
    return one(con, "SELECT * FROM sig_hold_ledger WHERE code=?", (code,))


def drain_group(con: sqlite3.Connection, group_id: str) -> list[dict]:
    """解冻投递：把本组全部「积压」整批改为「已投递」。

    只认注入当拍收进簿里的那批；解冻时不重读听法钉，避免口拧到对面后
    把已在簿上的积压改判成丢弃。返回被投递的簿行。
    """
    held = rows(
        con,
        "SELECT * FROM sig_hold_ledger WHERE group_id=? AND status=? ORDER BY seq ASC",
        (group_id, STATUS_HELD),
    )
    stamp = now()
    for r in held:
        con.execute(
            "UPDATE sig_hold_ledger SET status=?, delivered_at=? WHERE id=?",
            (STATUS_DELIVERED, stamp, r["id"]),
        )
        con.execute(
            "UPDATE pending_signals SET status=? WHERE ledger_code=? AND status=?",
            (STATUS_DELIVERED, r["code"], STATUS_HELD),
        )
    return [
        one(
            con,
            "SELECT * FROM sig_hold_ledger WHERE id=?",
            (r["id"],),
        )
        for r in held
    ]


def list_ledger(group_id: str | None = None) -> list[dict]:
    with db() as con:
        if group_id:
            return rows(
                con,
                "SELECT * FROM sig_hold_ledger WHERE group_id=? ORDER BY seq ASC",
                (group_id,),
            )
        return rows(con, "SELECT * FROM sig_hold_ledger ORDER BY group_id, seq ASC")
