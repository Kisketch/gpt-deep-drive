#!/usr/bin/env python3
"""prefix_freeze.py — 前缀冻结哨兵（CP2 的机械化执行，零依赖）。

为什么存在：system 前缀字面漂移会使 prompt cache 命中率归零（缓存按前缀匹配），
且漂移往往是无意的（塞了日期/轮次状态进去）。本脚本把"前缀未漂移"变成可校验事实。

用法（用 -I 隔离运行，避免加载工作区里的同名模块）：
  python -I prefix_freeze.py freeze <prefix.txt>   # 首次冻结，生成 <prefix.txt>.lock
  python -I prefix_freeze.py check  <prefix.txt>   # 校验；退出码 0=未漂移 1=漂移 2=未冻结/出错

lock 文件内容：字节级 SHA256（hex）+ 字节数 + 行数快照。
"""
import hashlib
import sys
from pathlib import Path

USAGE = "用法: python -I prefix_freeze.py {freeze|check} <prefix-file>"


def digest_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_lock(lock: Path) -> tuple[str, str, str]:
    lines = [l.strip() for l in lock.read_text(encoding="utf-8").splitlines() if l.strip()]
    sha = lines[0] if lines else ""
    lines_field = next((l for l in lines if l.startswith("lines=")), "")
    bytes_field = next((l for l in lines if l.startswith("bytes=")), "")
    return sha, lines_field, bytes_field


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in {"freeze", "check"}:
        print(__doc__)
        print(USAGE)
        return 2
    mode, target = sys.argv[1], Path(sys.argv[2])
    if not target.is_file():
        print(f"[prefix-freeze] 找不到目标文件: {target}")
        return 2
    raw = target.read_bytes()
    lock = target.with_suffix(target.suffix + ".lock")
    now_sha = digest_bytes(raw)
    now_lines = f"lines={len(raw.splitlines())}"
    now_bytes = f"bytes={len(raw)}"

    if mode == "freeze":
        if lock.is_file():
            old_sha, _, _ = read_lock(lock)
            if old_sha == now_sha:
                print(f"[prefix-freeze] OK: 内容与上次冻结一致，lock 未变 ({now_sha[:12]}…)")
                return 0
            print("[prefix-freeze] 注意: 覆盖已有 lock（内容已变化）。若非刻意，先回滚再 freeze。")
        lock.write_text(f"{now_sha}\n{now_bytes}\n{now_lines}\n", encoding="utf-8")
        print(f"[prefix-freeze] 已冻结 {target.name} -> {lock.name} ({now_sha[:12]}…, {now_bytes})")
        return 0

    # mode == "check"
    if not lock.is_file():
        print("[prefix-freeze] 未冻结: 先运行 freeze。未冻结的前缀等于没有漂移检测。")
        return 2
    old_sha, old_lines, old_bytes = read_lock(lock)
    if old_sha == now_sha:
        print(f"[prefix-freeze] OK: 前缀未漂移 ({now_sha[:12]}…) — 缓存前缀完好")
        return 0
    print(f"[prefix-freeze] 漂移! 当前 {now_sha[:12]}… != 记录 {old_sha[:12]}…")
    if old_bytes and old_bytes != now_bytes:
        print(f"[prefix-freeze] 字节数变化: {old_bytes} -> {now_bytes}")
    if old_lines and old_lines != now_lines:
        print(f"[prefix-freeze] 行数变化: {old_lines} -> {now_lines}")
    print("[prefix-freeze] 处置: 刻意改动 -> 重新 freeze; 无意改动 -> 回滚。"
          "前缀漂移会使缓存命中率归零。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
