"""等待本地 HTTP 服务就绪，供 start-simple.bat 调用。

以 100 毫秒间隔轮询，避免批处理 ping 延时造成的秒级等待。
仅使用标准库，不引入额外依赖。
"""

from __future__ import annotations

import argparse
import time
import urllib.error
import urllib.request


def wait_http(url: str, timeout: float, interval: float) -> int:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while True:
        try:
            with opener.open(url, timeout=0.2) as response:
                if response.status < 400:
                    return 0
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        if time.monotonic() >= deadline:
            return 1
        time.sleep(interval)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument("--interval", type=float, default=0.1)
    args = parser.parse_args()
    return wait_http(args.url, args.timeout, args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
