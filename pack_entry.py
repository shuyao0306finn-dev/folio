"""打包入口：双击 .app 直接开界面，出错写日志并弹窗，不静默消失。"""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path


def _log_path() -> Path:
    home = Path.home()
    base = home / "Library" / "Logs" if sys.platform == "darwin" else home / ".folio" / "logs"
    base.mkdir(parents=True, exist_ok=True)
    return base / "Folio.log"


def _alert(message: str) -> None:
    """打包后没有终端，出错只能弹窗，否则用户看到的就是「双击没反应」。"""
    text = " ".join(str(message).split())[:400].replace('"', "'").replace("\\", "/")
    if sys.platform == "darwin":
        os.system(f'osascript -e \'display dialog "{text}" buttons {{"好"}} default button 1 with title "Folio"\' >/dev/null 2>&1')
    else:
        print(text, file=sys.stderr)


def run() -> int:
    from folio.cli import main as cli_main

    argv = sys.argv[1:]
    gui_mode = not argv  # 双击图标 = 没有参数 = 直接开界面
    if gui_mode:
        argv = ["ui"]

    frozen = bool(getattr(sys, "frozen", False))
    if frozen and gui_mode:
        # 双击启动时没有终端，输出只能落日志文件，不然出错就彻底看不见
        try:
            stream = open(_log_path(), "a", buffering=1, encoding="utf-8")
            sys.stdout = stream
            sys.stderr = stream
            print(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} =====")
        except OSError:
            pass

    try:
        return cli_main(argv)
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(exc.code, file=sys.stderr)
            if gui_mode:
                _alert(exc.code)
        raise
    except Exception as exc:  # 兜底：任何未预期异常都要让人看见
        traceback.print_exc()
        if gui_mode:
            _alert(f"Folio 出错了：{exc}\n详细日志：{_log_path()}")
        return 1


if __name__ == "__main__":
    sys.exit(run())
