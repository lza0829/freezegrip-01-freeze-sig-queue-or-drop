"""主证：口拧到对面后另冻乙注 sig-hold-yi，两档必须对调。

甲主袋走积压档后，把口拧到「挂起丢弃」，再冻乙组并注 sig-hold-yi：
  1) 乙这笔必须落沉没井，不得进积压簿（对调成立）；
  2) 反方向再拧回「积压待解冻」，另冻乙（先解开）再注一笔必须进簿；
  3) 只会丢弃的实现在反方向那一步会失败，夹具据此挡住。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _harness as H


def _thaw_if_needed(api: H.Api, gid: str) -> None:
    fs = {r["group_id"]: r for r in api.get("/冻态")}
    if fs[gid]["frozen"]:
        api.thaw(gid)


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db).start()
        try:
            # 甲主袋：积压档
            api.set_fate("积压待解冻")
            api.freeze("grp-alpha", "甲主袋")
            r = api.inject("grp-alpha", "task-a1", "TERM")
            H.check(r["status"] == "积压", "甲应入簿")
            api.thaw("grp-alpha")

            # 口拧到对面：丢弃档，另冻乙注 sig-hold-yi
            api.set_fate("挂起丢弃")
            api.freeze("grp-beta", "乙主袋")
            rb = api.inject("grp-beta", "task-b1", "TERM")
            H.check(rb["status"] == "已丢弃", f"乙对调后应丢弃, got {rb['status']}")
            H.check(bool(rb["sink_code"]), "乙丢弃应带井码")
            H.check(rb["ledger_code"] is None, "乙丢弃不得带簿码")
            H.check(api.ledger("grp-beta") == [], "乙积压簿应为空")
            H.check(len(api.sink("grp-beta")) == 1, "乙沉没井应有 1 笔")
            # 甲先前的簿不受乙影响
            led_a = api.ledger("grp-alpha")
            H.check(len(led_a) == 1 and led_a[0]["status"] == "已投递", "甲簿应仍为已投递")
            api.thaw("grp-beta")
            H.check(
                api.signals("grp-beta")[0]["status"] == "已丢弃",
                "解冻后乙仍不得冒充已投递",
            )

            # 再拧回积压档：另冻乙（乙已解冻）注一笔，必须进簿
            api.set_fate("积压待解冻")
            api.freeze("grp-beta", "乙再袋")
            rb2 = api.inject("grp-beta", "task-b2", "TERM")
            H.check(rb2["status"] == "积压", f"反方向应入簿, got {rb2['status']}")
            H.check(bool(rb2["ledger_code"]), "反方向应带簿码")
            H.check(api.sink("grp-beta") != [] and len(api.ledger("grp-beta")) == 1,
                    "反方向：簿 1 笔、井仍 1 笔")

            v = api.verify()
            H.check(v["ok"], f"合缝应一致, issues={v['issues']}")
            print("assert_fate_swap: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
