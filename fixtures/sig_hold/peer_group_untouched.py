"""旁证：乙组冻态与积压簿在甲主袋前后各抄一份，签面禁串到甲。

先在乙组自带一笔已投递的积压簿记录（乙冻 → 注 → 解冻），然后再跑甲主袋：
  1) 甲挂起前先抄乙（乙冻态为否、簿上恰有一笔已投递、井为空）；
  2) 甲注入前后各抄乙，乙的冻结、簿、井一律逐字段不变；
  3) 甲处理期间乙那笔簿记录的 id/状态/投递时间不得被改动；
  4) 任何落在簿/井的码不得带 grp-beta 以外的组（即甲操作不外溢到乙）。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _harness as H


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db).start()
        try:
            # 先在乙组留下可被误改的簿记录
            api.set_fate("积压待解冻")
            api.freeze("grp-beta", "乙自备")
            api.inject("grp-beta", "task-b1", "TERM")
            api.thaw("grp-beta")
            assert len(api.ledger("grp-beta")) == 1, "乙自备应恰一笔簿"

            before = H.snapshot_group(api, "grp-beta")

            api.freeze("grp-alpha", "甲主袋")
            during = H.snapshot_group(api, "grp-beta")
            api.inject("grp-alpha", "task-a1", "TERM")
            api.thaw("grp-alpha")
            after = H.snapshot_group(api, "grp-beta")

            for label, snap in (("挂起后", during), ("注入解冻后", after)):
                H.check(snap["frozen"] == before["frozen"], f"{label} 乙冻态被串")
                H.check(snap["ledger"] == before["ledger"], f"{label} 乙积压簿被串")
                H.check(snap["sink"] == before["sink"], f"{label} 乙沉没井被串")

            H.check(before["frozen"] is False, "乙不应被冻")
            H.check(len(before["ledger"]) == 1, "乙簿应仍是一笔")
            H.check(before["ledger"][0]["status"] == "已投递", "乙那一笔应已投递")

            # 甲操作后，簿/井里凡属乙的都必须仍是乙，不得混入甲任务
            for row in api.ledger("grp-beta"):
                H.check(row["group_id"] == "grp-beta" and row["task_id"].startswith("task-b"),
                        f"乙簿被串入甲内容: {row}")
            for row in api.sink("grp-beta"):
                H.check(row["group_id"] == "grp-beta", f"乙井被串: {row}")

            print("peer_group_untouched: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
