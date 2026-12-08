"""主证：解冻未返回时再注一笔，不得一进簿一进井无解释。

两条线程：
  T1 发解冻；T2 在解冻持锁的时间窗内再注一笔。
两种口向都必须得到可解释的结果，且不得同时把同一笔挂进簿与井：
  - 积压档：解冻前已在簿的那笔由本次解冻投递；时间窗内新注那笔因
    解冻已提交而看到「未冻」，走直投。簿与待投表须逐笔对得上。
  - 丢弃档：解冻前入井的那笔留井；时间窗内新注那笔直投；积压簿为空。
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _harness as H


def run_case(fate: str) -> None:
    with H.TempDb() as db:
        api = H.Api(db, env={"FREEZEGRIP_THAW_DELAY_MS": "1500"}).start()
        try:
            api.set_fate(fate)
            api.freeze("grp-alpha", "甲主袋")
            # 解冻前先落一笔，确保解冻确有投递/留井动作
            first = api.inject("grp-alpha", "task-a1", "TERM")

            thaw_result: dict = {}
            thaw_err: list = []

            def do_thaw():
                try:
                    thaw_result["r"] = api.thaw("grp-alpha")
                except Exception as e:  # noqa: BLE001
                    thaw_err.append(e)

            t1 = threading.Thread(target=do_thaw)
            t1.start()
            time.sleep(0.4)  # 落在解冻持锁的时间窗内
            second = api.inject("grp-alpha", "task-a2", "TERM")
            t1.join(timeout=30)

            H.check(not thaw_err, f"解冻应成功: {thaw_err}")
            H.check("r" in thaw_result, "解冻应返回")

            # 解释一致性：第一笔在解冻前已落簿/井，必须在解冻回执里体现
            # 或（直投路径下）在待投表里明确为直投。
            led = api.ledger("grp-alpha")
            sink = api.sink("grp-alpha")
            sigs = {s["id"]: s for s in api.signals("grp-alpha")}
            all_sigs = api.signals("grp-alpha")

            # 同一笔绝不既挂簿码又挂井码
            for s in all_sigs:
                H.check(
                    not (s["ledger_code"] and s["sink_code"]),
                    f"待投#{s['id']} 同时挂簿与井: {s}",
                )

            if fate == "积压待解冻":
                H.check(len(sink) == 0, "积压档不得落井")
                H.check(len(led) >= 1, "积压档第一笔应在簿上")
                # 第二笔：解冻提交后直投，或若仍排在解冻之前则同投；两者都须已投递
                H.check(second["status"] in ("已投递", "积压"),
                        f"第二笔状态应可解释, got {second['status']}")
                if second["status"] == "积压":
                    H.check(any(r["code"] == second["ledger_code"] for r in led),
                            "第二笔若积压应在簿上可抄")
                # 解冻后，解冻前已投的那批都应是已投递
                for r in led:
                    if r["id"] in {x["id"] for x in thaw_result["r"]["delivered"]}:
                        H.check(r["status"] == "已投递", f"{r['code']} 解冻应投递")
                # 最终所有积压不得残留未投递
                H.check(
                    all(r["status"] == "已投递" for r in api.ledger("grp-alpha")),
                    "解冻返回后积压簿不得残留积压",
                )
                # 事记卷里须有两段可解释记录：积压落簿 与 解冻投递
                ev = [e["kind"] for e in api.get("/事记")]
                H.check("解冻投递" in ev, "事记卷应有解冻投递一笔")
            else:
                H.check(len(led) == 0, "丢弃档积压簿应为空")
                H.check(len(sink) >= 1, "丢弃档应在井上可核")
                H.check(second["status"] in ("已投递", "已丢弃"),
                        f"第二笔状态应可解释, got {second['status']}")
                H.check(
                    all(r["status"] == "沉没" for r in api.sink("grp-alpha")),
                    "井上一律沉没，不得被改成已投递",
                )
                H.check(
                    all(
                        not (s["sink_code"] and s["status"] == "已投递")
                        for s in api.signals("grp-alpha")
                    ),
                    "沉没井不得冒充已投递",
                )

            v = api.verify()
            H.check(v["ok"], f"合缝应一致, issues={v['issues']}")
            print(f"twin_inject_during_thaw[{fate}]: ok")
        finally:
            api.kill()


def main() -> int:
    run_case("积压待解冻")
    run_case("挂起丢弃")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
