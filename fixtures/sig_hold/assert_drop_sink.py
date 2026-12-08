"""主证：丢弃档——冻结中注入后落沉没井，解冻后不得冒充已投递。

听法钉为「挂起丢弃」，甲组挂起，对 task-a1 注 TERM（sig-hold-jia）：
  1) 注入当拍应在沉没井可核到一行（状态 沉没），回执带井码；
  2) 积压簿必须为空——丢弃不得串进积压簿；
  3) 解冻后沉没井仍在、状态不变；积压簿仍空；
  4) 待投表该笔状态应恒为 已丢弃，解冻后仍不得变成 已投递；
  5) 冻组合缝 ok。
"""
from __future__ import annotations

import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

import _harness as H


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db).start()
        try:
            api.set_fate("挂起丢弃")
            api.freeze("grp-alpha", "甲主袋")

            r = api.inject("grp-alpha", "task-a1", "TERM")
            H.check(r["status"] == "已丢弃", f"注入当拍应为已丢弃, got {r['status']}")
            code = r["sink_code"]
            H.check(bool(code), "丢弃回执应带沉没井码")

            sink = api.sink("grp-alpha")
            H.check(len(sink) == 1 and sink[0]["code"] == code, "沉没井应可核到该笔")
            H.check(sink[0]["status"] == "沉没", "井上应为沉没")
            H.check(len(api.ledger("grp-alpha")) == 0, "丢弃档不得落积压簿")

            thaw = api.thaw("grp-alpha")
            H.check(len(thaw["delivered"]) == 0, "解冻不得投递任何笔")
            H.check(len(thaw["sunk"]) == 1, "解冻回执应报 1 笔留井")

            sink2 = api.sink("grp-alpha")
            H.check(len(sink2) == 1 and sink2[0]["status"] == "沉没", "解冻后井仍沉没")
            H.check(len(api.ledger("grp-alpha")) == 0, "解冻后积压簿仍应为空")

            sigs = api.signals("grp-alpha")
            H.check(sigs[0]["status"] == "已丢弃", "待投表应恒为已丢弃, 不得冒充已投递")

            v = api.verify()
            H.check(v["ok"], f"合缝应一致, issues={v['issues']}")
            print("assert_drop_sink: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
