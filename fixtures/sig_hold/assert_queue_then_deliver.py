"""主证：积压档——冻结中注入后进积压簿，解冻后必须已投递。

甲组挂起，听法钉为「积压待解冻」，对 task-a1 注 TERM（sig-hold-jia）：
  1) 注入当拍应在积压簿抄到一行（状态 积压），待投表同码；
  2) 解冻后该簿行应变为 已投递 且 delivered_at 有值；
  3) 待投表同步 已投递；冻组合缝 ok；
  4) 不得出现在沉没井。
"""
from __future__ import annotations

import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

import _harness as H


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db).start()
        try:
            api.set_fate("积压待解冻")
            api.freeze("grp-alpha", "甲主袋")

            r = api.inject("grp-alpha", "task-a1", "TERM")
            H.check(r["status"] == "积压", f"注入当拍应为积压, got {r['status']}")
            code = r["ledger_code"]
            H.check(bool(code), "注入回执应带积压簿码")

            led = api.ledger("grp-alpha")
            H.check(len(led) == 1 and led[0]["code"] == code, "积压簿应抄到该笔")
            H.check(led[0]["status"] == "积压", "解冻前簿上应为积压")
            H.check(led[0]["delivered_at"] is None, "解冻前不应有投递时间")
            H.check(len(api.sink("grp-alpha")) == 0, "积压档不得落沉没井")

            thaw = api.thaw("grp-alpha")
            H.check(len(thaw["delivered"]) == 1, "解冻应投递 1 笔")
            H.check(thaw["delivered"][0]["status"] == "已投递", "解冻回执应为已投递")

            led2 = api.ledger("grp-alpha")
            H.check(led2[0]["status"] == "已投递", "解冻后簿上应为已投递")
            H.check(led2[0]["delivered_at"], "解冻后应有投递时间")
            H.check(len(api.sink("grp-alpha")) == 0, "解冻后仍不得落沉没井")

            sigs = api.signals("grp-alpha")
            H.check(sigs[0]["status"] == "已投递", "待投表应已投递")

            v = api.verify()
            H.check(v["ok"], f"合缝应一致, issues={v['issues']}")
            print("assert_queue_then_deliver: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
