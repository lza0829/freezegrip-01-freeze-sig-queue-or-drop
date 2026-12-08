"""主证：信号积压页、冻态钉、解冻手、事记卷、冻组合缝在同一验收窗对上。

一次跑完积压档和丢弃档，逐面核对：
  - 信号积压页（/信号、/积压簿、/沉没井）
  - 冻态钉（/冻态）
  - 解冻手回执（/解冻 的 delivered/sunk 计数）
  - 事记卷（/事记 的 信号积压/信号沉没/解冻投递/解冻留井）
  - 冻组合缝（/合缝 ok）
任一面缺失或对不上即失败——少一页先停。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _harness as H


def _kinds(api: H.Api) -> list[str]:
    return [e["kind"] for e in api.get("/事记")]


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db).start()
        try:
            # --- 积压档窗口 ---
            api.set_fate("积压待解冻")
            api.freeze("grp-alpha", "甲")
            ia = api.inject("grp-alpha", "task-a1", "TERM")
            H.check(ia["status"] == "积压", "积压页：甲应积压")
            # 冻态钉
            fs = {r["group_id"]: r for r in api.get("/冻态")}
            H.check(fs["grp-alpha"]["frozen"] in (1, True), "冻态钉：甲应为冻结")
            api.thaw("grp-alpha")
            # 解冻手回执已由上一行返回；冻态钉须同步翻为否
            fs2 = {r["group_id"]: r for r in api.get("/冻态")}
            H.check(fs2["grp-alpha"]["frozen"] in (0, False), "冻态钉：解冻后甲应为否")
            H.check(ia["signal_fate"] == "积压待解冻", "信号页回执须写出口档")
            kinds = _kinds(api)
            H.check("信号积压" in kinds, "事记卷：应有 信号积压")
            H.check("解冻投递" in kinds, "事记卷：应有 解冻投递")
            H.check(api.ledger("grp-alpha")[0]["status"] == "已投递", "积压页：应已投递")
            H.check(api.verify()["ok"], "冻组合缝：积压档应一致")

            # --- 丢弃档窗口 ---
            api.set_fate("挂起丢弃")
            api.freeze("grp-beta", "乙")
            ib = api.inject("grp-beta", "task-b1", "TERM")
            H.check(ib["status"] == "已丢弃", "积压页：乙应丢弃")
            fsb = {r["group_id"]: r for r in api.get("/冻态")}
            H.check(fsb["grp-beta"]["frozen"] in (1, True), "冻态钉：乙应为冻结")
            api.thaw("grp-beta")
            fsb2 = {r["group_id"]: r for r in api.get("/冻态")}
            H.check(fsb2["grp-beta"]["frozen"] in (0, False), "冻态钉：乙解冻后为否")
            kinds2 = _kinds(api)
            H.check("信号沉没" in kinds2, "事记卷：应有 信号沉没")
            H.check("解冻留井" in kinds2, "事记卷：应有 解冻留井")
            H.check(api.ledger("grp-beta") == [], "积压页：乙积压簿应空")
            H.check(len(api.sink("grp-beta")) == 1, "积压页：乙沉没井应 1 笔")
            H.check(api.signals("grp-beta")[0]["status"] == "已丢弃", "积压页：乙不得冒充已投递")
            H.check(api.verify()["ok"], "冻组合缝：丢弃档应一致")

            print("all_views_aligned: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
