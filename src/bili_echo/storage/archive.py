"""按月归档的 JSONL 历史记录存储与全量 JSON 导出。"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterable

CN_TZ = timezone(timedelta(hours=8))


def month_key_from_ts(view_at: int) -> str:
    dt = datetime.fromtimestamp(max(0, int(view_at)), tz=CN_TZ)
    return dt.strftime("%Y-%m")


class MonthlyJsonArchive:
    """将观看记录按 YYYY-MM 落盘为人类可读的 JSONL 文件并保持去重。"""

    def __init__(self, history_dir: Path) -> None:
        self.history_dir = history_dir

    def upsert_records(self, records: Iterable[dict[str, Any]]) -> dict[str, int]:
        """按月合并并去重写入 JSONL，返回各月写入条数。"""
        self.history_dir.mkdir(parents=True, exist_ok=True)
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rec in records:
            mkey = month_key_from_ts(int(rec.get("view_at") or 0))
            buckets[mkey].append(rec)

        summary: dict[str, int] = {}
        for mkey, incoming in buckets.items():
            path = self.history_dir / f"{mkey}.jsonl"
            existing: dict[tuple[str, int], dict[str, Any]] = {}
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                        k = (str(obj.get("item_key", "")), int(obj.get("view_at") or 0))
                        existing[k] = obj
                    except ValueError:
                        continue

            for rec in incoming:
                k = (str(rec.get("item_key", "")), int(rec.get("view_at") or 0))
                existing[k] = rec

            ordered = sorted(
                existing.values(),
                key=lambda x: int(x.get("view_at") or 0),
                reverse=True,
            )
            tmp_path = path.with_suffix(".jsonl.tmp")
            with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
                for obj in ordered:
                    f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            os.replace(tmp_path, path)
            summary[mkey] = len(ordered)
        return summary

    def list_months(self) -> list[dict[str, Any]]:
        if not self.history_dir.exists():
            return []
        result: list[dict[str, Any]] = []
        for path in sorted(self.history_dir.glob("*.jsonl"), reverse=True):
            line_count = sum(1 for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())
            result.append(
                {
                    "month": path.stem,
                    "file": str(path),
                    "records": line_count,
                    "size_bytes": path.stat().st_size,
                }
            )
        return result

    def clear_all(self) -> None:
        if not self.history_dir.exists():
            return
        for path in self.history_dir.glob("*.jsonl"):
            path.unlink(missing_ok=True)
