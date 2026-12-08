"""一次跑完全部信号积压口夹具。

用法：./.venv/bin/python fixtures/sig_hold/run_all.py
任一夹具失败即非零退出。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

CASES = [
    HERE / "assert_queue_then_deliver.py",
    HERE / "assert_drop_sink.py",
    HERE / "assert_fate_swap.py",
    HERE / "all_views_aligned.py",
    HERE / "twin_inject_during_thaw.py",
    HERE / "unfrozen_direct.py",
    HERE / "peer_group_untouched.py",
    HERE / "entry_isolation.py",
    ROOT / "fixtures" / "crash_api_mid_inject.py",
]


def main() -> int:
    failed = []
    for case in CASES:
        print(f"--- {case.name} ---")
        r = subprocess.run([sys.executable, str(case)], cwd=str(ROOT))
        if r.returncode != 0:
            failed.append(case.name)
    if failed:
        print(f"失败: {', '.join(failed)}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
