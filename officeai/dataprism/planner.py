"""Structured, deterministic data analysis plans — no model-generated code."""

from __future__ import annotations

import json
import math
from typing import Any

import pandas as pd

from ..llm import LLMError, Provider, chat_json
from .data import _fmt_number, json_value


class DataPrismError(ValueError):
    """The analysis plan is invalid or cannot be executed on this dataset."""


NUMERIC_AGGS = {"sum", "mean", "median", "min", "max"}
ALL_AGGS = NUMERIC_AGGS | {"count", "nunique"}
OPS = {"=", "!=", ">", ">=", "<", "<=", "contains", "not_contains"}
GRAINS = {"day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y"}
GRAIN_CN = {"day": "日", "week": "周", "month": "月", "quarter": "季度", "year": "年"}
CHART_TYPES = {"bar", "line", "pie", "kpi", "table"}

AGG_SYNONYMS = {
    "合计": "sum", "总和": "sum", "求和": "sum", "sum": "sum",
    "mean": "mean", "average": "mean", "平均": "mean", "平均值": "mean", "均值": "mean",
    "median": "median", "中位数": "median",
    "min": "min", "最小": "min", "最小值": "min",
    "max": "max", "最大": "max", "最大值": "max",
    "count": "count", "计数": "count", "数量": "count",
    "nunique": "nunique", "去重计数": "nunique",
}
GRAIN_SYNONYMS = {
    "day": "day", "日": "day", "天": "day",
    "week": "week", "周": "week",
    "month": "month", "月": "month", "月份": "month",
    "quarter": "quarter", "季": "quarter", "季度": "quarter",
    "year": "year", "年": "year",
}
OP_SYNONYMS = {
    "==": "=", "eq": "=", "equals": "=", "等于": "=",
    "!=": "!=", "ne": "!=", "不等于": "!=",
    ">": ">", "大于": ">", ">=": ">=", "大于等于": ">=",
    "<": "<", "小于": "<", "<=": "<=", "小于等于": "<=",
    "contains": "contains", "包含": "contains",
    "not_contains": "not_contains", "不包含": "not_contains",
}
CHART_SYNONYMS = {
    "bar": "bar", "柱状图": "bar", "条形图": "bar",
    "line": "line", "折线图": "line", "趋势图": "line",
    "pie": "pie", "饼图": "pie", "环形图": "pie",
    "kpi": "kpi", "指标": "kpi", "数字": "kpi",
    "table": "table", "表格": "table",
}


def _clean_str(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _normalize_filter(raw: Any, frame: pd.DataFrame) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    column = _clean_str(raw.get("column") or raw.get("field"))
    if not column:
        return None
    if column not in frame.columns:
        raise DataPrismError(f"筛选条件里的字段不存在：{column}")
    op = _clean_str(raw.get("op") or raw.get("operator") or "=").lower()
    op = OP_SYNONYMS.get(op, op)
    if op not in OPS:
        raise DataPrismError(f"不支持的筛选操作：{op}")
    value = raw.get("value")
    if isinstance(value, (list, dict)):
        raise DataPrismError("筛选值必须是单个值。")
    return {"column": column, "op": op, "value": value}


def normalize_plan(raw: Any, frame: pd.DataFrame) -> dict[str, Any]:
    """Clamp a model-produced plan into a small, safe grammar."""

    if not isinstance(raw, dict):
        raise DataPrismError("分析计划必须是一个 JSON 对象。")
    columns = list(frame.columns)
    group_by = _clean_str(raw.get("group_by") or raw.get("group") or "")
    if group_by.lower() in ("", "null", "none", "无"):
        group_by = None
    if group_by is not None and group_by not in columns:
        raise DataPrismError(f"分组字段不存在：{group_by}")

    metric_raw = raw.get("metric") or raw.get("measure")
    metric: dict[str, str] | None = None
    agg = "count"
    if isinstance(metric_raw, str):
        metric_raw = {"column": metric_raw}
    if isinstance(metric_raw, dict):
        column = _clean_str(metric_raw.get("column") or metric_raw.get("field"))
        if column in ("", "null", "none"):
            column = ""
        if column:
            if column not in columns:
                raise DataPrismError(f"指标字段不存在：{column}")
            agg = _clean_str(metric_raw.get("agg") or metric_raw.get("aggregation") or raw.get("agg") or "sum").lower()
            agg = AGG_SYNONYMS.get(agg, agg)
            if agg not in ALL_AGGS:
                agg = "sum" if pd.api.types.is_numeric_dtype(frame[column]) else "count"
            if agg in NUMERIC_AGGS and not pd.api.types.is_numeric_dtype(frame[column]):
                raise DataPrismError(f"字段「{column}」不是数字，不能做{agg}聚合。")
            label = _clean_str(metric_raw.get("label")) or (
                f"{column}（{AGG_CN[agg]}）" if agg in AGG_CN else column
            )
            metric = {"column": column, "agg": agg, "label": label}
        else:
            metric = None
            agg = "count"
    else:
        metric = None
        agg = "count"

    filters: list[dict[str, Any]] = []
    raw_filters = raw.get("filters") or raw.get("filter") or []
    if isinstance(raw_filters, dict):
        raw_filters = [raw_filters]
    if isinstance(raw_filters, list):
        for item in raw_filters:
            normalized = _normalize_filter(item, frame)
            if normalized is not None:
                filters.append(normalized)
    else:
        raise DataPrismError("filters 必须是数组。")

    grain = _clean_str(raw.get("time_grain") or raw.get("grain")).lower()
    grain = GRAIN_SYNONYMS.get(grain, grain)
    if grain not in GRAINS:
        grain = None
    if grain is not None:
        if group_by is None or not pd.api.types.is_datetime64_any_dtype(frame[group_by]):
            raise DataPrismError("time_grain 需要把 group_by 设为日期字段。")

    chart = _clean_str(raw.get("chart") or raw.get("chart_type")).lower()
    chart = CHART_SYNONYMS.get(chart, chart)
    if chart not in CHART_TYPES:
        chart = "kpi" if group_by is None else ("line" if grain else "bar")
    if group_by is None and chart not in ("kpi", "table"):
        chart = "kpi"
    if group_by is not None and chart == "kpi":
        chart = "line" if grain else "bar"

    if group_by is None:
        sort = "none"
    elif grain:
        sort = "asc"
    else:
        sort = _clean_str(raw.get("sort") or "desc").lower()
        if sort not in ("asc", "desc", "none"):
            sort = "desc"

    default_limit = {"line": 60, "table": 100, "bar": 12, "pie": 8, "kpi": 1}[chart]
    try:
        limit = int(raw.get("limit") or default_limit)
    except (TypeError, ValueError):
        limit = default_limit
    limit = max(1, min(120, limit))

    metric_label = metric["label"] if metric else "记录数"
    group_label = group_by or "指标"
    title = _clean_str(raw.get("title"))[:120]
    if not title:
        title = f"{metric_label} · 按{group_label}" if group_by else metric_label
    explanation = _clean_str(raw.get("explanation") or raw.get("reason"))[:300]
    return {
        "title": title,
        "group_by": group_by,
        "metric": metric,
        "filters": filters,
        "time_grain": grain,
        "sort": sort,
        "limit": limit,
        "chart": chart,
        "explanation": explanation,
    }


AGG_CN = {
    "sum": "合计", "mean": "平均", "median": "中位数", "min": "最小值", "max": "最大值",
    "count": "计数", "nunique": "去重计数",
}


def _condition_label(item: dict[str, Any]) -> str:
    symbol = {"=": "=", "!=": "≠", ">": ">", ">=": "≥", "<": "<", "<=": "≤"}.get(item["op"], item["op"])
    return f"{item['column']} {symbol} {item['value']}"


def describe_plan(plan: dict[str, Any]) -> str:
    parts: list[str] = []
    if plan.get("filters"):
        parts.append("筛选 " + " 且 ".join(_condition_label(item) for item in plan["filters"]))
    if plan.get("group_by"):
        grain = plan.get("time_grain")
        parts.append(f"按「{plan['group_by']}」" + (f"以{GRAIN_CN.get(grain, grain)}为粒度" if grain else "") + "分组")
    metric = plan.get("metric")
    if metric:
        parts.append(f"计算「{metric['column']}」的{AGG_CN.get(metric['agg'], metric['agg'])}")
    else:
        parts.append("统计记录数")
    if plan.get("group_by"):
        if plan.get("time_grain"):
            parts.append("按时间从早到晚排列")
            if plan.get("limit"):
                parts.append(f"最多展示最近 {min(plan['limit'], 120)} 个时间段")
        else:
            if plan.get("sort") != "none":
                parts.append("按结果" + ("从高到低" if plan["sort"] == "desc" else "从低到高"))
            if plan.get("limit"):
                parts.append(f"取前 {min(plan['limit'], 120)} 组")
    return "；".join(parts) + "。"


def _apply_filters(frame: pd.DataFrame, filters: list[dict[str, Any]]) -> pd.DataFrame:
    result = frame
    for item in filters:
        column, op, value = item["column"], item["op"], item["value"]
        series = result[column]
        if op in ("contains", "not_contains"):
            mask = series.astype(str).str.contains(str(value), case=False, na=False, regex=False)
            if op == "not_contains":
                mask = ~mask
        elif pd.api.types.is_datetime64_any_dtype(series):
            try:
                target = pd.to_datetime(value)
            except Exception as exc:
                raise DataPrismError(f"筛选值「{value}」不是有效日期。") from exc
            comparisons = {"=": series == target, "!=": series != target, ">": series > target,
                           ">=": series >= target, "<": series < target, "<=": series <= target}
            mask = comparisons.get(op)
            if mask is None:
                raise DataPrismError(f"日期字段不支持筛选操作：{op}")
        elif pd.api.types.is_numeric_dtype(series):
            try:
                target = float(value)
            except (TypeError, ValueError) as exc:
                raise DataPrismError(f"筛选值「{value}」不是数字。") from exc
            comparisons = {"=": series == target, "!=": series != target, ">": series > target,
                           ">=": series >= target, "<": series < target, "<=": series <= target}
            mask = comparisons.get(op)
            if mask is None:
                raise DataPrismError(f"数字字段不支持筛选操作：{op}")
        else:
            text = series.astype(str)
            if op == "=":
                mask = text == str(value)
            elif op == "!=":
                mask = text != str(value)
            else:
                raise DataPrismError(f"文本字段不支持筛选操作：{op}（可用 =、!=、contains）")
        result = result[mask.fillna(False)]
    return result


def _scalar_aggregate(frame: pd.DataFrame, metric: dict[str, str] | None) -> Any:
    if metric is None:
        return int(len(frame))
    column, agg = metric["column"], metric["agg"]
    series = frame[column]
    if agg == "count":
        return int(series.count())
    if agg == "nunique":
        return int(series.nunique(dropna=True))
    clean = pd.to_numeric(series, errors="coerce")
    if agg == "sum":
        value = clean.sum()
    elif agg == "mean":
        value = clean.mean()
    elif agg == "median":
        value = clean.median()
    elif agg == "min":
        value = clean.min()
    else:
        value = clean.max()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return json_value(value)


def _x_value(value: Any) -> Any:
    if isinstance(value, pd.Period):
        return str(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return json_value(value)


def _empty_result(plan: dict[str, Any], answer: str) -> dict[str, Any]:
    label = plan["metric"]["label"] if plan["metric"] else "记录数"
    return {
        "title": plan["title"],
        "answer": answer,
        "columns": ([plan["group_by"], label] if plan["group_by"] else []),
        "rows": [],
        "chart": {"type": "table", "title": plan["title"]},
        "plan": plan,
        "explanation": describe_plan(plan),
        "total_groups": 0,
    }


def execute_plan(frame: pd.DataFrame, plan: dict[str, Any]) -> dict[str, Any]:
    """Execute a normalized plan without evaluating any model-generated code."""

    plan = normalize_plan(plan, frame)
    work = _apply_filters(frame, plan["filters"])
    if work.empty:
        return _empty_result(plan, "按这些筛选条件，没有匹配的数据。")

    metric = plan["metric"]
    metric_label = metric["label"] if metric else "记录数"
    filters_text = ""
    if plan["filters"]:
        filters_text = "（筛选：" + "；".join(_condition_label(item) for item in plan["filters"]) + "）"

    if plan["group_by"] is None:
        value = _scalar_aggregate(work, metric)
        if value is None:
            return _empty_result(plan, "这一列没有可用于计算的非空数值。")
        formatted = _fmt_number(value) if isinstance(value, (int, float)) else str(value)
        answer = f"{metric_label}为 {formatted}。{filters_text}"
        return {
            "title": plan["title"],
            "answer": answer,
            "columns": [],
            "rows": [],
            "chart": {"type": "kpi", "title": plan["title"], "value": value, "label": metric_label},
            "plan": plan,
            "explanation": describe_plan(plan),
            "total_groups": 1,
        }

    group_column = plan["group_by"]
    grouped_series = work[group_column]
    if plan["time_grain"]:
        try:
            grouped_series = grouped_series.dt.to_period(GRAINS[plan["time_grain"]])
        except Exception as exc:
            raise DataPrismError(f"无法按{plan['time_grain']}聚合日期：{exc}") from exc

    grouped = work.assign(__graph_group=grouped_series)
    if metric is None:
        series = grouped.groupby("__graph_group", dropna=True, observed=True).size()
    else:
        series = grouped.groupby("__graph_group", dropna=True, observed=True)[metric["column"]].agg(metric["agg"])
    series = series.dropna()
    if len(series) == 0:
        return _empty_result(plan, "按这个分组没有可用的数据。")

    raw_records = [{"raw_x": key, "y": json_value(value)} for key, value in series.items()]
    raw_records = [item for item in raw_records if item["y"] is not None]
    if not raw_records:
        return _empty_result(plan, "按这个分组没有可用的数据。")

    if plan["time_grain"]:
        raw_records.sort(key=lambda item: (str(item["raw_x"])))
    elif plan["sort"] == "desc":
        raw_records.sort(key=lambda item: float(item["y"]), reverse=True)
    elif plan["sort"] == "asc":
        raw_records.sort(key=lambda item: float(item["y"]))

    total_groups = len(raw_records)
    if plan["time_grain"] and total_groups > plan["limit"]:
        # For a time trend the limit means "the most recent N periods", not
        # the first N periods from years ago.
        shown = raw_records[-plan["limit"] :]
    else:
        shown = raw_records[: plan["limit"]]
    rows = [[_x_value(item["raw_x"]), item["y"]] for item in shown]

    # Build an honest deterministic narrative from the complete aggregated result.
    top = max(raw_records, key=lambda item: float(item["y"]))
    bottom = min(raw_records, key=lambda item: float(item["y"]))
    top_x = str(_x_value(top["raw_x"]))
    bottom_x = str(_x_value(bottom["raw_x"]))
    top_y = _fmt_number(float(top["y"]))
    bottom_y = _fmt_number(float(bottom["y"]))
    if plan["time_grain"]:
        first, last = raw_records[0], raw_records[-1]
        first_x, last_x = str(_x_value(first["raw_x"])), str(_x_value(last["raw_x"]))
        first_y, last_y = float(first["y"]), float(last["y"])
        direction = "上升" if last_y > first_y else ("下降" if last_y < first_y else "持平")
        answer = (
            f"{metric_label}从 {first_x} 的 {_fmt_number(first_y)} 变化到 {last_x} 的 {_fmt_number(last_y)}，"
            f"整体呈{direction}；峰值出现在 {top_x}（{top_y}）。{filters_text}"
        )
        if total_groups > len(shown):
            answer += f" 共 {total_groups} 个时间段，图表展示最近 {len(shown)} 个。"
    elif len(raw_records) == 1:
        answer = f"{plan['group_by']}「{top_x}」的{metric_label}为 {top_y}。{filters_text}"
    else:
        answer = (
            f"按{plan['group_by']}统计，{metric_label}最高的是「{top_x}」，为 {top_y}；"
            f"最低的是「{bottom_x}」，为 {bottom_y}。共 {total_groups} 组。{filters_text}"
        )
        if total_groups > len(shown):
            answer += f" 图表展示排序后的前 {len(shown)} 组。"

    chart = plan["chart"]
    if chart == "table":
        chart_payload: dict[str, Any] = {"type": "table", "title": plan["title"]}
    else:
        chart_payload = {
            "type": chart,
            "title": plan["title"],
            "x_label": plan["group_by"],
            "y_label": metric_label,
        }
    return {
        "title": plan["title"],
        "answer": answer,
        "columns": [plan["group_by"], metric_label],
        "rows": rows,
        "chart": chart_payload,
        "plan": plan,
        "explanation": describe_plan(plan),
        "total_groups": total_groups,
    }


def _grain_for_dates(series: pd.Series) -> str:
    cleaned = pd.to_datetime(series, errors="coerce").dropna()
    if len(cleaned) < 2:
        return "month"
    span_days = (cleaned.max() - cleaned.min()).days
    if span_days <= 45:
        return "day"
    if span_days <= 900:
        return "month"
    return "year"


def build_suggestions(frame: pd.DataFrame, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Useful one-click analyses, each with a precomputed plan (works offline)."""

    numeric = [name for name in profile.get("numeric_columns", []) if frame[name].nunique(dropna=True) > 1]
    dates = list(profile.get("date_columns", []))
    categories = list(profile.get("category_columns", []))
    suggestions: list[dict[str, Any]] = []

    def add(question: str, plan: dict[str, Any], tag: str = "") -> None:
        try:
            normalized = normalize_plan(plan, frame)
        except DataPrismError:
            return
        suggestions.append({"question": question, "plan": normalized, "tag": tag})

    if numeric:
        measure = numeric[0]
        total_label = f"{measure}（合计）"
        if dates:
            date_column = dates[0]
            grain = _grain_for_dates(frame[date_column])
            add(
                f"{measure}的{GRAIN_CN[grain]}度变化趋势如何？",
                {
                    "title": f"{measure}的{GRAIN_CN[grain]}度趋势",
                    "group_by": date_column, "time_grain": grain,
                    "metric": {"column": measure, "agg": "sum", "label": total_label},
                    "chart": "line", "limit": 60,
                },
                "趋势",
            )
        if categories:
            category = categories[0]
            add(
                f"各{category}的{measure}合计是多少？",
                {
                    "title": f"各{category}的{measure}对比",
                    "group_by": category,
                    "metric": {"column": measure, "agg": "sum", "label": total_label},
                    "chart": "bar", "sort": "desc", "limit": 10,
                },
                "对比",
            )
        add(
            f"{measure}的平均值是多少？",
            {
                "title": f"{measure}的平均水平",
                "group_by": None,
                "metric": {"column": measure, "agg": "mean", "label": f"{measure}（平均）"},
                "chart": "kpi",
            },
            "指标",
        )
        if len(categories) >= 2:
            category = categories[1]
            add(
                f"按{category}看，哪一类的{measure}最高？",
                {
                    "title": f"{category} · {measure}排行",
                    "group_by": category,
                    "metric": {"column": measure, "agg": "sum", "label": total_label},
                    "chart": "bar", "sort": "desc", "limit": 10,
                },
                "对比",
            )
        if len(numeric) >= 2 and len(suggestions) < 5:
            second = numeric[1]
            if categories:
                second_category = categories[0]
                add(
                    f"各{second_category}的{second}合计是多少？",
                    {
                        "title": f"各{second_category}的{second}对比",
                        "group_by": second_category,
                        "metric": {"column": second, "agg": "sum", "label": f"{second}（合计）"},
                        "chart": "bar", "sort": "desc", "limit": 10,
                    },
                    "对比",
                )
            else:
                add(
                    f"{second}的平均值是多少？",
                    {
                        "title": f"{second}的平均水平",
                        "group_by": None,
                        "metric": {"column": second, "agg": "mean", "label": f"{second}（平均）"},
                        "chart": "kpi",
                    },
                    "指标",
                )
    elif categories:
        category = categories[0]
        add(
            f"各{category}的记录数是多少？",
            {"title": f"各{category}的记录数", "group_by": category, "metric": None, "chart": "bar", "sort": "desc", "limit": 20},
            "分布",
        )
        if dates:
            date_column = dates[0]
            grain = _grain_for_dates(frame[date_column])
            add(
                f"记录数的{GRAIN_CN[grain]}度趋势如何？",
                {"title": "记录数趋势", "group_by": date_column, "time_grain": grain, "metric": None, "chart": "line", "limit": 60},
                "趋势",
            )
    add(
        "一共有多少条记录？",
        {"title": "记录总数", "group_by": None, "metric": None, "chart": "kpi"},
        "概览",
    )
    # De-duplicate while keeping order.
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in suggestions:
        if item["question"] not in seen:
            unique.append(item)
            seen.add(item["question"])
    return unique[:5]


_PLANNER_SYSTEM = """你是一个数据分析师。把用户的问题转换成针对当前数据集的 JSON 分析计划，只输出 JSON 对象，不要解释。
计划结构：
{
  "title": "简短中文标题",
  "group_by": "用于分组的列名" 或 null,
  "metric": {"column": "列名", "agg": "sum|mean|median|min|max|count|nunique", "label": "中文指标名"} 或 null,
  "filters": [{"column": "列名", "op": "=|!=|>|>=|<|<=|contains|not_contains", "value": "值"}],
  "time_grain": null 或 "day|week|month|quarter|year",
  "sort": "desc|asc|none",
  "limit": 1 到 120 的整数,
  "chart": "bar|line|pie|kpi|table",
  "explanation": "一句话说明你准备怎么算"
}
规则：
- 只能使用数据集中真实存在的列名；不要把列名翻译成别的词。
- 一次只选一个指标 metric；metric=null 表示统计行数。sum/mean/median 只能用于数字列。
- 按时间看趋势：group_by 设为日期列，同时设置 time_grain，chart=line，sort=asc，limit 可设 60。
- 分类对比：group_by 设为分类列，chart=bar 或 pie，sort=desc，limit 通常 8-12。
- 单值问题（总数、平均、最高值）：group_by=null，chart=kpi。
- 需要具体明细时 chart=table，limit 可以大一些。
- 问题中没有提到的筛选不要擅自添加；不确定时选择最直接的汇总。
- 如果问题要求预测、因果推断或数据中没有的信息，也要用可用列给出最接近的描述性分析，并在 explanation 中说明局限。
- 不要输出 Python、SQL 或可执行代码，只输出上述 JSON。"""


def _schema_for_model(frame: pd.DataFrame, profile: dict[str, Any]) -> dict[str, Any]:
    columns = []
    for detail in profile["column_details"]:
        item: dict[str, Any] = {"name": detail["name"], "type": detail["type"]}
        if detail.get("samples"):
            item["samples"] = detail["samples"][:3]
        if detail["type"] == "number" and "min" in detail:
            item["min"] = round(detail["min"], 4)
            item["max"] = round(detail["max"], 4)
        if detail["type"] == "date":
            item["min"] = detail.get("min")
            item["max"] = detail.get("max")
        if detail["type"] in ("category", "boolean") and detail.get("top_values"):
            item["top_values"] = [entry["value"] for entry in detail["top_values"][:5]]
        columns.append(item)
    sample_rows = []
    for record in frame.head(3).to_dict(orient="records"):
        sample_rows.append({str(key): json_value(value) for key, value in record.items()})
    return {
        "rows": int(len(frame)),
        "columns": columns,
        "sample_rows": sample_rows,
        "deterministic_insights": profile.get("insights", [])[:3],
    }


def ask_data(
    question: str,
    frame: pd.DataFrame,
    profile: dict[str, Any],
    provider: Provider | None,
) -> dict[str, Any]:
    """Ask a natural-language question. The model only emits a validated plan."""

    question = (question or "").strip()
    if not question:
        raise DataPrismError("问题不能为空。")
    if provider is None:
        raise DataPrismError("未配置大模型。可以直接点击上方的建议问题（它们不需要模型）。")
    schema = json.dumps(_schema_for_model(frame, profile), ensure_ascii=False)
    messages = [
        {"role": "system", "content": _PLANNER_SYSTEM},
        {"role": "user", "content": f"数据集摘要：\n{schema}\n\n用户问题：{question}\n\n只输出分析计划 JSON。"},
    ]
    try:
        raw = chat_json(messages, provider, temperature=0.1, max_tokens=900, timeout=120)
        try:
            plan = normalize_plan(raw, frame)
        except DataPrismError as exc:
            # One narrow retry with the validation error; still only a plan.
            messages.append({"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)})
            messages.append(
                {"role": "user", "content": f"这个计划不能执行：{exc}。请修正后只输出新的 JSON 计划。"}
            )
            raw = chat_json(messages, provider, temperature=0.1, max_tokens=900, timeout=120)
            plan = normalize_plan(raw, frame)
        return execute_plan(frame, plan)
    except LLMError as exc:
        raise DataPrismError(f"模型没有返回可用的分析计划：{exc}") from exc
