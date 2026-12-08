"""旁证：本入口只接信号积压页；在途写页不得触碰积压簿 / 沉没井。

冻结组下分别发起在途写（两档听法），积压簿与沉没井必须始终为空——
在途写走的是另一套听法，不得把写当成信号塞进簿/井。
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
            api.freeze("grp-alpha", "甲")
            for fate in ("积压待解冻", "挂起丢弃"):
                api.set_fate(fate)
                api.post("/组/grp-alpha/在途写", {"task_id": "task-a2", "bytes": 32})
                H.check(api.ledger("grp-alpha") == [], f"{fate}: 在途写不得进积压簿")
                H.check(api.sink("grp-alpha") == [], f"{fate}: 在途写不得进沉没井")
            # 在途写本身仍按写听法保留
            ws = api.get("/在途写?group_id=grp-alpha")
            H.check(all(w["status"] == "挂起保留" for w in ws), "在途写应为挂起保留")
            print("entry_isolation: ok")
            return 0
        finally:
            api.kill()


if __name__ == "__main__":
    raise SystemExit(main())
