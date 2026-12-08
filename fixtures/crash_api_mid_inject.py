"""主证：注入确认未落时杀 API 再拉起，簿井与口档须退回可读，不得半截已投递。

在 FREEZEGRIP_CRASH_POINT=mid_inject 下，服务在注入事务写到一半（簿/井/
待投表都已 INSERT，尚未提交）时 os._exit。要求：
  1) 进程确实被杀（非正常返回）；
  2) 拉起后积压簿与沉没井都可读，且不含半截那笔（事务整体回滚）；
  3) 口档（听法钉）仍可读；
  4) 不得出现「簿上有码、待投表却已投递」之类的半截状态，合缝 ok。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "sig_hold"))

import _harness as H


def main() -> int:
    with H.TempDb() as db:
        api = H.Api(db, env={"FREEZEGRIP_CRASH_POINT": "mid_inject"}).start()
        try:
            api.set_fate("积压待解冻")
            api.freeze("grp-alpha", "甲主袋")
            # 这次注入会在写事务中途被杀
            try:
                api.inject("grp-alpha", "task-a1", "TERM")
            except Exception:
                pass
            for _ in range(50):
                if api.proc.poll() is not None:
                    break
                import time

                time.sleep(0.1)
            code = api.proc.poll()
            H.check(code is not None and code != 0, f"API 应被崩溃点杀掉, poll={code}")
        finally:
            api.kill()

        # 杀后拉起，换不带崩溃点的环境
        api2 = H.Api(db).start()
        try:
            H.check(api2.proc.poll() is None, "重启后 API 应正常")
            led = api2.ledger("grp-alpha")
            sink = api2.sink("grp-alpha")
            H.check(led == [], "半截积压不得残留簿上")
            H.check(sink == [], "半截丢弃不得残留井上")
            H.check(api2.get("/策略")["signal_fate"] == "积压待解冻", "口档应仍可读")

            sigs = api2.signals("grp-alpha")
            for s in sigs:
                H.check(
                    not (s["ledger_code"] or s["sink_code"]),
                    f"半截待投不得残留: {s}",
                )
                H.check(s["status"] != "已投递", f"不得留下半截已投递: {s}")

            v = api2.verify()
            H.check(v["ok"], f"合缝应一致, issues={v['issues']}")

            # 重启后正常注入仍应可走通，证明簿/井接线未坏
            r = api2.inject("grp-alpha", "task-a1", "TERM")
            H.check(r["status"] == "积压", "重启后注入应恢复为积压")
            print("crash_api_mid_inject: ok")
            return 0
        finally:
            api2.kill()


if __name__ == "__main__":
    raise SystemExit(main())
