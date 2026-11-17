"""离线渲染任务通报图片（供其他通道复用，不依赖 Web 服务）。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", nargs="?", default="report", choices=["report", "remind", "statistics"])
    parser.add_argument("--month", default="")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    from bot.report_image import build_report_image, build_statistics_image

    if args.kind == "statistics":
        data, filename = build_statistics_image(month=args.month or None)
    else:
        data, filename = build_report_image(args.kind)

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    print(f"{filename}\t{len(data)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())