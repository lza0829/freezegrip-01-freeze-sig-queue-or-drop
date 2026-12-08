"""旁证：未冻组注同名两档都须直投。

不冻结甲组，分别在两种听法下对 task-a1 注 TERM（sig-hold-jia）：
  两档都应直投，既不入积压簿、也不进沉没井。
"""
from __future__ import annotations

import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

import _harness as H


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db).start()
        try:
            for fate in ("积压待解冻", "挂起丢弃"):
                api.set_fate(fate)
                r = api.inject("grp-alpha", "task-a1", "TERM")
                H.check(r["status"] == "已投递", f"{fate} 未冻组应直投, got {r['status']}")
                H.check(r["ledger_code"] is None, "未冻组不得入簿")
                H.check(r["sink_code"] is None, "未冻组不得入井")
                H.check(len(api.ledger("grp-alpha")) == 0, "未冻组积压簿应空")
                H.check(len(api.sink("grp-alpha")) == 0, "未冻组沉没井应空")
            print("unfrozen_direct: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
