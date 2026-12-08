from __future__ import annotations

import os
import time
from datetime import datetime, timezone

from app.db import begin, db, log, one, rows
from app.services import sig_fate
from app.services.sig_drop_sink import sink as drop_sink
from app.services.sig_hold_queue import queue as hold_queue


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _crash_point(name: str) -> None:
    """测试用确定性崩溃点。仅在夹具显式设置环境变量时触发，生产不生效。

    在写入事务中途 os._exit，模拟进程被杀；未提交的写入应整体回滚，
    重启后不得残留半截已投递。
    """
    if os.environ.get("FREEZEGRIP_CRASH_POINT") == name:
        os._exit(137)


def _thaw_delay() -> None:
    """测试用：解冻持写锁后停留一段时间再返回。

    该窗口内并发的挂起窗注入会在 BEGIN IMMEDIATE 上排队，等解冻提交后
    看到已解冻，走直投路径——结果可解释，不会半截夹在簿与井之间。
    """
    ms = int(os.environ.get("FREEZEGRIP_THAW_DELAY_MS", "0") or "0")
    if ms > 0:
        time.sleep(ms / 1000.0)


def _groups_with_con(con):
    gs = rows(con, "SELECT * FROM groups ORDER BY id")
    for g in gs:
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (g["id"],))
        g["frozen"] = bool(fs and fs["frozen"])
        g["freeze_since"] = fs["since"] if fs else None
        g["task_count"] = one(
            con, "SELECT COUNT(*) AS c FROM tasks WHERE group_id=?", (g["id"],)
        )["c"]
    return gs


def list_groups():
    with db() as con:
        return _groups_with_con(con)


def list_tasks(group_id: str | None = None):
    with db() as con:
        if group_id:
            return rows(con, "SELECT * FROM tasks WHERE group_id=? ORDER BY id", (group_id,))
        return rows(con, "SELECT * FROM tasks ORDER BY group_id, id")


def get_policy():
    with db() as con:
        return one(con, "SELECT * FROM policy WHERE id=1")


def save_policy(body: dict):
    with db() as con:
        begin(con)
        con.execute(
            "UPDATE policy SET signal_fate=?, write_fate=?, half_freeze_rollback=?, cross_group_block=? WHERE id=1",
            (
                body.get("signal_fate") or sig_fate.FATE_HOLD,
                body.get("write_fate") or "挂起保留",
                1 if body.get("half_freeze_rollback", True) else 0,
                1 if body.get("cross_group_block", True) else 0,
            ),
        )
        log(con, "听法", f"信号积压口命运 -> {body.get('signal_fate') or sig_fate.FATE_HOLD}")
        return one(con, "SELECT * FROM policy WHERE id=1")


def freeze_group(group_id: str, reason: str = ""):
    with db() as con:
        begin(con)
        g = one(con, "SELECT * FROM groups WHERE id=?", (group_id,))
        if not g:
            raise ValueError("进程组不存在")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        if fs and fs["frozen"]:
            raise ValueError("该组已冻结")
        now = _now()
        con.execute(
            "UPDATE freeze_state SET frozen=1, since=?, reason=? WHERE group_id=?",
            (now, reason or "人工挂起", group_id),
        )
        con.execute("UPDATE tasks SET state=? WHERE group_id=?", ("冻结", group_id))
        log(con, "挂起", f"{group_id} 已冻结")
        return one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))


def thaw_group(group_id: str):
    """解冻并在同一写事务内把本组积压簿整批投递。

    BEGIN IMMEDIATE 让解冻与并发的挂起窗注入串行：
    要么注入先落进积压簿、由本次解冻投递；要么注入排队到解冻之后，
    看到已解冻而直投。两条路径都会在事记卷里留下可解释的一笔。
    沉没井一行不碰，绝不把丢弃改写成已投递。
    """
    with db() as con:
        begin(con)
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        if not fs or not fs["frozen"]:
            raise ValueError("该组未冻结")
        con.execute(
            "UPDATE freeze_state SET frozen=0, since=NULL, reason='' WHERE group_id=?",
            (group_id,),
        )
        con.execute(
            "UPDATE tasks SET state=? WHERE group_id=? AND state=?",
            ("运行", group_id, "冻结"),
        )

        # 时间窗：解冻尚未返回时，后续并发注入会排在本事务之后。
        _thaw_delay()

        delivered = hold_queue.drain_group(con, group_id)

        # 测试用：解冻已改簿但尚未提交/未返回时被杀，应整体回滚。
        _crash_point("mid_thaw")
        if delivered:
            log(
                con,
                "解冻投递",
                f"{group_id} 积压簿投递 {len(delivered)} 笔:"
                f"{','.join(r['code'] for r in delivered)}",
            )

        sunk = rows(
            con,
            "SELECT * FROM sig_drop_sink WHERE group_id=?",
            (group_id,),
        )
        if sunk:
            log(
                con,
                "解冻留井",
                f"{group_id} 沉没井保持 {len(sunk)} 笔，未投递:"
                f"{','.join(r['code'] for r in sunk)}",
            )

        held = rows(
            con,
            "SELECT * FROM inflight_writes WHERE group_id=? AND status=?",
            (group_id, "挂起保留"),
        )
        for w in held:
            con.execute(
                "UPDATE inflight_writes SET status=? WHERE id=?",
                ("解冻写出", w["id"]),
            )
            con.execute(
                "UPDATE tasks SET writes_held=MAX(writes_held-1,0) WHERE id=?",
                (w["task_id"],),
            )
        log(con, "解冻", f"{group_id} 已解冻; 积压投递 {len(delivered)} 笔; 沉没井留 {len(sunk)} 笔")
        return {
            "freeze_state": one(
                con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,)
            ),
            "delivered": delivered,
            "sunk": sunk,
        }


def inject_signal(group_id: str, task_id: str, sig: str):
    """信号积压页「挂起信号口」唯一入口。

    命途在注入当拍裁决并落库；解冻不重判。
    - 冻结中 + 积压待解冻 -> 积压簿
    - 冻结中 + 挂起丢弃   -> 沉没井
    - 未冻结             -> 直投（两档都直投）
    """
    with db() as con:
        begin(con)
        t = one(con, "SELECT * FROM tasks WHERE id=? AND group_id=?", (task_id, group_id))
        if not t:
            raise ValueError("任务不在该组")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        frozen = bool(fs and fs["frozen"])
        fate = (pol["signal_fate"] if pol else None) or sig_fate.FATE_HOLD
        ledger_code = None
        sink_code = None
        if not frozen:
            status = "已投递"
            con.execute(
                "INSERT INTO pending_signals(group_id, task_id, sig, status, at) VALUES (?,?,?,?,?)",
                (group_id, task_id, sig, status, _now()),
            )
            log(con, "信号直投", f"{group_id}/{task_id} {sig} 未冻组直投（入口={sig_fate.ENTRY}）")
        elif fate == sig_fate.FATE_DROP:
            row = drop_sink.sink(con, group_id=group_id, task_id=task_id, sig=sig)
            sink_code = row["code"]
            status = "已丢弃"
            con.execute(
                "INSERT INTO pending_signals(group_id, task_id, sig, status, at, sink_code) VALUES (?,?,?,?,?,?)",
                (group_id, task_id, sig, status, _now(), sink_code),
            )
            log(con, "信号沉没", f"{group_id}/{task_id} {sig} -> 沉没井 {sink_code}（挂起丢弃）")
        else:
            row = hold_queue.enqueue(
                con, group_id=group_id, task_id=task_id, sig=sig, source=sig_fate.ENTRY
            )
            ledger_code = row["code"]
            status = "积压"
            con.execute(
                "INSERT INTO pending_signals(group_id, task_id, sig, status, at, ledger_code) VALUES (?,?,?,?,?,?)",
                (group_id, task_id, sig, status, _now(), ledger_code),
            )
            log(con, "信号积压", f"{group_id}/{task_id} {sig} -> 积压簿 {ledger_code}（积压待解冻）")

        # 测试用：注入已落簿/井/待投表但未提交时被杀，应整体回滚。
        _crash_point("mid_inject")

        return {
            "group_id": group_id,
            "task_id": task_id,
            "sig": sig,
            "frozen": frozen,
            "signal_fate": fate if frozen else "直投",
            "status": status,
            "ledger_code": ledger_code,
            "sink_code": sink_code,
            "signals": rows(
                con,
                "SELECT * FROM pending_signals WHERE group_id=? ORDER BY id DESC LIMIT 20",
                (group_id,),
            ),
        }


def inject_write(group_id: str, task_id: str, nbytes: int):
    with db() as con:
        begin(con)
        t = one(con, "SELECT * FROM tasks WHERE id=? AND group_id=?", (task_id, group_id))
        if not t:
            raise ValueError("任务不在该组")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        if fs and fs["frozen"]:
            if pol and pol["write_fate"] == "挂起拒写":
                status = "已拒绝"
            else:
                status = "挂起保留"
                con.execute(
                    "UPDATE tasks SET writes_held=writes_held+1 WHERE id=?",
                    (task_id,),
                )
        else:
            status = "已写出"
        con.execute(
            "INSERT INTO inflight_writes(group_id, task_id, bytes, status) VALUES (?,?,?,?)",
            (group_id, task_id, int(nbytes), status),
        )
        log(con, "在途写", f"{task_id} {nbytes}B -> {status}")
        return rows(
            con,
            "SELECT * FROM inflight_writes WHERE group_id=? ORDER BY id DESC LIMIT 20",
            (group_id,),
        )


def verify():
    """冻组合缝：冻态、任务、积压簿、沉没井、待投表逐一对上。"""
    with db() as con:
        issues = []
        for fs in rows(con, "SELECT * FROM freeze_state"):
            gid = fs["group_id"]
            tasks = rows(con, "SELECT * FROM tasks WHERE group_id=?", (gid,))
            if fs["frozen"]:
                bad = [t["id"] for t in tasks if t["state"] != "冻结"]
                if bad:
                    issues.append(f"{gid} 已冻但任务未冻: {','.join(bad)}")
            else:
                bad = [t["id"] for t in tasks if t["state"] == "冻结"]
                if bad:
                    issues.append(f"{gid} 未冻但任务仍冻: {','.join(bad)}")

        # 积压簿中未投递的，待投表须仍是「积压」
        for r in rows(con, "SELECT * FROM sig_hold_ledger WHERE status='积压'"):
            ps = one(
                con,
                "SELECT * FROM pending_signals WHERE ledger_code=? AND status='积压'",
                (r["code"],),
            )
            if not ps:
                issues.append(f"{r['code']} 在积压簿但待投表已非积压")
        # 已投递的簿行，待投表须已投递
        for r in rows(con, "SELECT * FROM sig_hold_ledger WHERE status='已投递'"):
            ps = one(
                con,
                "SELECT * FROM pending_signals WHERE ledger_code=? AND status='已投递'",
                (r["code"],),
            )
            if not ps:
                issues.append(f"{r['code']} 已投递但待投表未同步")
        # 沉没井永不得出现在已投递的待投表里
        for r in rows(con, "SELECT * FROM sig_drop_sink"):
            ps = one(
                con,
                "SELECT * FROM pending_signals WHERE sink_code=? AND status='已投递'",
                (r["code"],),
            )
            if ps:
                issues.append(f"{r['code']} 沉没井却冒充已投递")
        # 任何待投行不得同时挂簿与井
        for r in rows(con, "SELECT * FROM pending_signals"):
            if r["ledger_code"] and r["sink_code"]:
                issues.append(f"待投#{r['id']} 同时挂积压簿与沉没井")

        return {
            "ok": len(issues) == 0,
            "issues": issues,
            "groups": _groups_with_con(con),
            "policy": one(con, "SELECT * FROM policy WHERE id=1"),
            "ledger": rows(
                con, "SELECT * FROM sig_hold_ledger ORDER BY group_id, seq"
            ),
            "sink": rows(
                con, "SELECT * FROM sig_drop_sink ORDER BY group_id, seq"
            ),
        }
