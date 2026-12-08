"""沉没井：挂起窗内按「挂起丢弃」命运到即丢弃的信号。

沉没井只记本组被丢的信号，每笔有可核的码（SINK-组-序号）。
解冻时沉没井一行不碰、不冒充已投递；任何投递动作不得回写沉没井。
"""
from __future__ import annotations

import sqlite3

from app.db import db, now, one, rows

STATUS_SUNK = "沉没"


def _next_seq(con: sqlite3.Connection, group_id: str) -> int:
    r = con.execute(
        "SELECT COALESCE(MAX(seq), 0) AS s FROM sig_drop_sink WHERE group_id=?",
        (group_id,),
    ).fetchone()
    return int(r["s"]) + 1


def code_for(group_id: str, seq: int) -> str:
    return f"SINK-{group_id}-{seq:04d}"


def sink(
    con: sqlite3.Connection,
    *,
    group_id: str,
    task_id: str,
    sig: str,
    reason: str = "挂起丢弃",
) -> dict:
    """到即丢弃：沉入井中，返回可核对的井行。调用方负责事务边界。"""
    seq = _next_seq(con, group_id)
    code = code_for(group_id, seq)
    con.execute(
        """
        INSERT INTO sig_drop_sink
          (code, seq, group_id, task_id, sig, reason, dropped_at, status)
        VALUES (?,?,?,?,?,?,?,?)
        """,
        (code, seq, group_id, task_id, sig, reason, now(), STATUS_SUNK),
    )
    return one(con, "SELECT * FROM sig_drop_sink WHERE code=?", (code,))


def list_sink(group_id: str | None = None) -> list[dict]:
    with db() as con:
        if group_id:
            return rows(
                con,
                "SELECT * FROM sig_drop_sink WHERE group_id=? ORDER BY seq ASC",
                (group_id,),
            )
        return rows(con, "SELECT * FROM sig_drop_sink ORDER BY group_id, seq ASC")
