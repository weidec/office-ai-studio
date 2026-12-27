"""Spreadsheet loading, profiling and local persistence."""

from __future__ import annotations

import io
import math
import pickle
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..storage import new_id, read_json, write_json


class DatasetError(ValueError):
    """A spreadsheet cannot be loaded or analyzed."""


MAX_ROWS = 300_000


def _decode_bytes(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "gb18030", "big5", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _looks_like_date_name(name: str) -> bool:
    low = name.lower()
    return any(key in low for key in ("date", "time", "day", "month", "year", "日期", "时间", "月份", "年月", "季度"))


def _maybe_parse_dates(frame: pd.DataFrame) -> pd.DataFrame:
    for column in frame.columns:
        series = frame[column]
        if pd.api.types.is_datetime64_any_dtype(series) or pd.api.types.is_numeric_dtype(series):
            continue
        if pd.api.types.is_bool_dtype(series):
            continue
        non_null = series.dropna().astype(str).str.strip()
        if non_null.empty:
            continue
        looks_date = non_null.head(40).str.match(
            r"^\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?|^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
        ).mean() >= 0.6
        if not (_looks_like_date_name(str(column)) or looks_date):
            continue
        parsed = pd.to_datetime(series, errors="coerce")
        if parsed.notna().sum() >= max(1, int(series.notna().sum() * 0.8)):
            frame[column] = parsed
    return frame


def load_dataframe(filename: str, data: bytes) -> pd.DataFrame:
    """Load CSV/TSV/XLSX bytes into a clean DataFrame."""

    suffix = Path(filename).suffix.lower()
    if not data:
        raise DatasetError("文件是空的。")
    try:
        if suffix in (".csv", ".tsv", ".txt"):
            text = _decode_bytes(data)
            frame = pd.read_csv(io.StringIO(text), sep=None, engine="python")
        elif suffix in (".xlsx", ".xlsm"):
            frame = pd.read_excel(io.BytesIO(data), sheet_name=0)
        elif suffix == ".xls":
            raise DatasetError("暂不支持旧版 .xls，请另存为 .xlsx 或 .csv 后上传。")
        else:
            raise DatasetError("只支持 CSV、TSV、XLSX 表格文件。")
    except DatasetError:
        raise
    except Exception as exc:
        raise DatasetError(f"表格解析失败：{exc}") from exc
    if frame is None or frame.empty:
        raise DatasetError("表格里没有数据行。")
    if len(frame) > MAX_ROWS:
        raise DatasetError(f"数据超过 {MAX_ROWS:,} 行，本工具的浏览器分析定位小型到中型数据。")
    frame = frame.dropna(how="all").reset_index(drop=True)
    frame.columns = [str(column).strip() or f"列{i + 1}" for i, column in enumerate(frame.columns)]
    # Make duplicate labels predictable.
    seen: dict[str, int] = {}
    cleaned_columns: list[str] = []
    for column in frame.columns:
        count = seen.get(column, 0)
        cleaned_columns.append(column if count == 0 else f"{column}_{count + 1}")
        seen[column] = count + 1
    frame.columns = cleaned_columns
    frame = _maybe_parse_dates(frame)
    return frame


def json_value(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.strftime("%Y-%m-%d") if value.hour == 0 and value.minute == 0 and value.second == 0 else value.isoformat()
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer, int)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if not math.isfinite(number) else number
    if isinstance(value, pd.Period):
        return str(value)
    if isinstance(value, pd.Timedelta):
        return str(value)
    return str(value)


def _fmt_number(value: float) -> str:
    value = float(value)
    if abs(value) >= 1000:
        return f"{value:,.0f}" if abs(value - round(value)) < 1e-6 else f"{value:,.2f}"
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}"
    if abs(value) >= 1:
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{value:.4g}"


def _semantic_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "date"
    if pd.api.types.is_numeric_dtype(series):
        return "number"
    unique = int(series.nunique(dropna=True))
    rows = len(series)
    if unique <= 24 and unique <= max(12, int(rows * 0.4)):
        return "category"
    return "text"


def profile_dataframe(frame: pd.DataFrame) -> dict[str, Any]:
    """Deterministic data checkup used by the UI and by the AI planner."""

    rows, columns = len(frame), len(frame.columns)
    details: list[dict[str, Any]] = []
    numeric_columns: list[str] = []
    date_columns: list[str] = []
    category_columns: list[str] = []
    insights: list[str] = []

    duplicates = int(frame.duplicated().sum())
    memory_bytes = int(frame.memory_usage(deep=True).sum())

    for column in frame.columns:
        series = frame[column]
        semantic = _semantic_type(series)
        missing = int(series.isna().sum())
        unique = int(series.nunique(dropna=True))
        detail: dict[str, Any] = {
            "name": str(column),
            "type": semantic,
            "dtype": str(series.dtype),
            "missing": missing,
            "missing_pct": round(missing / rows * 100, 1) if rows else 0.0,
            "unique": unique,
            "samples": [],
            "top_values": [],
        }
        non_null = series.dropna()
        if semantic in ("category", "boolean", "text"):
            counts = non_null.astype(str).value_counts().head(5)
            detail["top_values"] = [{"value": str(key), "count": int(value)} for key, value in counts.items()]
            detail["samples"] = [str(value) for value in non_null.drop_duplicates().head(5).tolist()]
        elif semantic == "date":
            detail["samples"] = [str(json_value(value)) for value in non_null.drop_duplicates().head(3).tolist()]
            if not non_null.empty:
                detail["min"] = str(json_value(non_null.min()))
                detail["max"] = str(json_value(non_null.max()))
                date_columns.append(str(column))
        elif semantic == "number":
            numeric_columns.append(str(column))
            clean = pd.to_numeric(series, errors="coerce").dropna()
            if not clean.empty:
                detail["min"] = float(clean.min())
                detail["max"] = float(clean.max())
                detail["mean"] = round(float(clean.mean()), 4)
                detail["median"] = round(float(clean.median()), 4)
                detail["sum"] = round(float(clean.sum()), 4)
                detail["samples"] = [clean.iloc[index].item() if hasattr(clean.iloc[index], "item") else clean.iloc[index] for index in range(min(5, len(clean)))]
                try:
                    counts, edges = np.histogram(clean.astype(float), bins=min(10, max(3, int(math.sqrt(len(clean))))))
                    detail["histogram"] = {
                        "labels": [f"{_fmt_number(float(edges[i]))}–{_fmt_number(float(edges[i + 1]))}" for i in range(len(counts))],
                        "counts": [int(value) for value in counts],
                    }
                except Exception:
                    pass
        if semantic == "category":
            category_columns.append(str(column))
        details.append(detail)

    for column in details:
        if column["missing_pct"] >= 20:
            insights.append(f"{column['name']} 有 {column['missing_pct']}% 的缺失值，使用相关结论时要留意。")
    if duplicates:
        insights.append(f"发现 {duplicates:,} 行完全重复的数据，占 {duplicates / rows * 100:.1f}%。")

    for column in [item for item in details if item["type"] == "number"][:4]:
        if "mean" in column:
            insights.append(
                f"{column['name']}：均值 {_fmt_number(column['mean'])}，中位数 {_fmt_number(column['median'])}，"
                f"范围 {_fmt_number(column['min'])} ~ {_fmt_number(column['max'])}。"
            )
    for column in [item for item in details if item["type"] == "category"][:2]:
        if column["top_values"]:
            top = column["top_values"][0]
            share = round(top["count"] / rows * 100, 1) if rows else 0
            insights.append(f"{column['name']} 中「{top['value']}」出现最多，共 {top['count']:,} 次（{share}%）。")

    correlations: list[dict[str, Any]] = []
    if 2 <= len(numeric_columns) <= 15:
        try:
            numeric_frame = frame[numeric_columns].apply(pd.to_numeric, errors="coerce")
            matrix = numeric_frame.corr(numeric_only=True)
            for i, left in enumerate(numeric_columns):
                for right in numeric_columns[i + 1 :]:
                    value = matrix.loc[left, right]
                    if pd.notna(value) and abs(float(value)) >= 0.5:
                        correlations.append({"a": left, "b": right, "r": round(float(value), 2)})
            correlations.sort(key=lambda item: -abs(item["r"]))
            correlations = correlations[:4]
            for item in correlations:
                strength = "强" if abs(item["r"]) >= 0.75 else "中等"
                direction = "正" if item["r"] > 0 else "负"
                insights.append(f"{item['a']} 与 {item['b']} 呈{strength}{direction}相关（r = {item['r']}）。")
        except Exception:
            correlations = []

    if not insights:
        insights.append(f"数据包含 {rows:,} 行、{columns} 列；没有发现明显缺失、重复或异常集中的字段。")
    top_insights = insights[:8]
    return {
        "rows": rows,
        "columns": columns,
        "duplicate_rows": duplicates,
        "memory_bytes": memory_bytes,
        "column_details": details,
        "numeric_columns": numeric_columns,
        "date_columns": date_columns,
        "category_columns": category_columns,
        "correlations": correlations,
        "insights": top_insights,
    }


class DatasetStore:
    """Datasets persisted under the local data dir; DataFrames are pickled locally."""

    def __init__(self, data_dir: str | Path):
        self.root = Path(data_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.frames_dir = self.root / "frames"
        self.frames_dir.mkdir(exist_ok=True)
        self.index_path = self.root / "index.json"
        self._lock = threading.RLock()
        state = read_json(self.index_path, {"datasets": []}) or {"datasets": []}
        self.items: list[dict[str, Any]] = state.get("datasets", []) if isinstance(state, dict) else []
        self._cache: dict[str, pd.DataFrame] = {}

    def _save_index(self) -> None:
        write_json(self.index_path, {"version": 1, "datasets": self.items})

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {key: value for key, value in item.items() if key != "profile"}
                | {"insights": item.get("profile", {}).get("insights", [])[:2]}
                for item in self.items
            ]

    def add(self, filename: str, data: bytes) -> dict[str, Any]:
        frame = load_dataframe(filename, data)
        profile = profile_dataframe(frame)
        with self._lock:
            dataset_id = new_id("ds_")
            item = {
                "id": dataset_id,
                "filename": Path(filename).name,
                "title": Path(filename).stem or Path(filename).name,
                "file_type": Path(filename).suffix.lower().lstrip("."),
                "bytes": len(data),
                "rows": int(len(frame)),
                "columns": int(len(frame.columns)),
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                "profile": profile,
            }
            with (self.frames_dir / f"{dataset_id}.pkl").open("wb") as handle:
                pickle.dump(frame, handle, protocol=pickle.HIGHEST_PROTOCOL)
            self.items.append(item)
            self._cache[dataset_id] = frame
            self._save_index()
            return item

    def get(self, dataset_id: str) -> tuple[dict[str, Any], pd.DataFrame]:
        with self._lock:
            item = next((item for item in self.items if item["id"] == dataset_id), None)
            if item is None:
                raise KeyError("数据集不存在。")
            frame = self._cache.get(dataset_id)
            if frame is None:
                path = self.frames_dir / f"{dataset_id}.pkl"
                try:
                    with path.open("rb") as handle:
                        frame = pickle.load(handle)
                except FileNotFoundError as exc:
                    raise KeyError("数据集文件已丢失，请重新上传。") from exc
                self._cache[dataset_id] = frame
            return item, frame

    def remove(self, dataset_id: str) -> bool:
        with self._lock:
            before = len(self.items)
            self.items = [item for item in self.items if item["id"] != dataset_id]
            self._cache.pop(dataset_id, None)
            if len(self.items) == before:
                return False
            path = self.frames_dir / f"{dataset_id}.pkl"
            try:
                path.unlink()
            except OSError:
                pass
            self._save_index()
            return True
