from __future__ import annotations

import io
import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from officeai.dataprism.data import DatasetError, DatasetStore, load_dataframe
from officeai.dataprism.planner import (
    DataPrismError,
    ask_data,
    build_suggestions,
    execute_plan,
    normalize_plan,
)
from officeai.llm import Provider


ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "examples" / "dataprism" / "coffee_sales.csv"


class DataPrismTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / "tests" / ".test-tmp"
        root.mkdir(exist_ok=True)
        self.case_dir = root / ("case-" + uuid.uuid4().hex[:12])
        self.case_dir.mkdir()
        self.addCleanup(shutil.rmtree, self.case_dir, True)
        self.store = DatasetStore(self.case_dir / "datasets")
        self.item = self.store.add("coffee_sales.csv", CSV_PATH.read_bytes())
        self.frame = self.store.get(self.item["id"])[1]
        self.profile = self.item["profile"]

    def test_profile_captures_types_missing_values_and_insights(self):
        self.assertEqual(387, self.profile["rows"])
        self.assertEqual(10, self.profile["columns"])
        self.assertEqual(["销售额", "成本", "销量", "单价", "满意度"], self.profile["numeric_columns"])
        self.assertEqual(["日期"], self.profile["date_columns"])
        self.assertEqual(["地区", "门店", "产品类别", "产品"], self.profile["category_columns"])
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(self.frame["日期"]))
        self.assertEqual(3, self.profile["duplicate_rows"])
        self.assertTrue(any("重复" in line for line in self.profile["insights"]))
        self.assertTrue(any("销售额" in line for line in self.profile["insights"]))
        satisfaction = next(col for col in self.profile["column_details"] if col["name"] == "满意度")
        self.assertGreater(satisfaction["missing"], 0)
        sales = next(col for col in self.profile["column_details"] if col["name"] == "销售额")
        self.assertIn("histogram", sales)
        self.assertAlmostEqual(float(self.frame["销售额"].mean()), sales["mean"], places=2)
        # Store survives a restart.
        reopened = DatasetStore(self.case_dir / "datasets")
        self.assertEqual(1, len(reopened.list()))
        self.assertEqual(self.item["id"], reopened.list()[0]["id"])
        self.assertEqual(387, len(reopened.get(self.item["id"])[1]))

    def test_suggestions_are_executable_and_match_pandas(self):
        suggestions = build_suggestions(self.frame, self.profile)
        self.assertEqual(5, len(suggestions))
        self.assertEqual(
            ["销售额的月度变化趋势如何？", "各地区的销售额合计是多少？", "销售额的平均值是多少？"],
            [item["question"] for item in suggestions[:3]],
        )
        self.assertEqual({"趋势", "对比", "指标"}, {item["tag"] for item in suggestions})

        trend = execute_plan(self.frame, suggestions[0]["plan"])
        self.assertEqual("line", trend["chart"]["type"])
        self.assertEqual(12, len(trend["rows"]))
        self.assertEqual("2025-01", trend["rows"][0][0])
        self.assertIn("2025-12", trend["rows"][-1][0])
        self.assertIn("峰值", trend["answer"])
        self.assertIn("上升", trend["answer"])
        self.assertIn("按时间从早到晚", trend["explanation"])
        self.assertNotIn("从低到高", trend["explanation"])
        monthly = self.frame.assign(month=self.frame["日期"].dt.strftime("%Y-%m")).groupby("month")["销售额"].sum()
        self.assertAlmostEqual(float(monthly["2025-06"]), trend["rows"][5][1], places=1)

        recent = execute_plan(self.frame, {
            "group_by": "日期", "time_grain": "month", "chart": "line", "limit": 3,
            "metric": {"column": "销售额", "agg": "sum"},
        })
        self.assertEqual(["2025-10", "2025-11", "2025-12"], [row[0] for row in recent["rows"]])
        self.assertIn("最近 3 个", recent["answer"])
        self.assertEqual(12, recent["total_groups"])

        regions = execute_plan(self.frame, suggestions[1]["plan"])
        self.assertEqual("bar", regions["chart"]["type"])
        self.assertEqual("华东", regions["rows"][0][0])
        manual = self.frame.groupby("地区")["销售额"].sum().sort_values(ascending=False)
        self.assertAlmostEqual(float(manual.iloc[0]), regions["rows"][0][1], places=2)
        self.assertEqual(4, regions["total_groups"])
        self.assertIn("华东", regions["answer"])
        self.assertIn("西南", regions["answer"])

        mean_result = execute_plan(self.frame, suggestions[2]["plan"])
        self.assertEqual("kpi", mean_result["chart"]["type"])
        self.assertAlmostEqual(float(self.frame["销售额"].mean()), mean_result["chart"]["value"], places=2)
        self.assertIn("销售额（平均）", mean_result["answer"])

    def test_filters_aliases_sort_and_validation(self):
        raw_plan = {
            "title": "咖啡品类的地区销售",
            "group_by": "地区",
            "metric": {"column": "销售额", "agg": "合计", "label": "销售额（合计）"},
            "filters": [{"column": "产品类别", "op": "等于", "value": "咖啡"}],
            "chart": "柱状图",
            "sort": "desc",
            "limit": 2,
        }
        plan = normalize_plan(raw_plan, self.frame)
        self.assertEqual("sum", plan["metric"]["agg"])
        self.assertEqual("bar", plan["chart"])
        self.assertEqual([{"column": "产品类别", "op": "=", "value": "咖啡"}], plan["filters"])
        result = execute_plan(self.frame, plan)
        coffee = self.frame[self.frame["产品类别"] == "咖啡"].groupby("地区")["销售额"].sum().sort_values(ascending=False)
        self.assertEqual(2, len(result["rows"]))
        self.assertEqual(coffee.index[0], result["rows"][0][0])
        self.assertAlmostEqual(float(coffee.iloc[0]), result["rows"][0][1], places=2)
        self.assertIn("筛选", result["answer"])
        self.assertIn("前 2 组", result["answer"])

        count_plan = execute_plan(self.frame, {"group_by": "地区", "chart": "bar"})
        self.assertEqual(int(len(self.frame)), sum(row[1] for row in count_plan["rows"]))
        self.assertEqual("记录数", count_plan["columns"][1])

        kpi_count = execute_plan(self.frame, {"group_by": None})
        self.assertEqual(len(self.frame), kpi_count["chart"]["value"])

        with self.assertRaises(DataPrismError):
            normalize_plan({"group_by": "不存在的列", "metric": None}, self.frame)
        with self.assertRaises(DataPrismError):
            normalize_plan({"group_by": None, "metric": {"column": "地区", "agg": "sum"}}, self.frame)
        with self.assertRaises(DataPrismError):
            normalize_plan({"group_by": "地区", "time_grain": "month"}, self.frame)
        with self.assertRaises(DataPrismError):
            execute_plan(self.frame, {"group_by": "地区", "filters": [{"column": "地区", "op": ">", "value": "华东"}]})
        empty = execute_plan(self.frame, {"group_by": "地区", "filters": [{"column": "地区", "op": "=", "value": "火星"}]})
        self.assertEqual([], empty["rows"])
        self.assertIn("没有匹配", empty["answer"])

    def test_natural_language_planning_retries_and_never_executes_code(self):
        provider = Provider("https://example.test/v1", "", "mock-model")
        captured = []
        valid = {
            "title": "各地区销售额",
            "group_by": "地区",
            "metric": {"column": "销售额", "agg": "sum", "label": "销售额（合计）"},
            "chart": "bar", "sort": "desc", "limit": 5,
        }
        calls = {"count": 0}

        def fake_chat_json(messages, prov, **kwargs):
            captured.append([dict(item) for item in messages])
            calls["count"] += 1
            if calls["count"] == 1:
                return {"group_by": "不存在的列", "metric": None}
            return valid

        with patch("officeai.dataprism.planner.chat_json", side_effect=fake_chat_json):
            result = ask_data("哪个地区的销售额最高？", self.frame, self.profile, provider)
        self.assertEqual(2, calls["count"])
        self.assertEqual("华东", result["rows"][0][0])
        self.assertEqual("bar", result["chart"]["type"])
        content = captured[0][-1]["content"]
        self.assertIn("销售额", content)
        self.assertIn("用户问题：哪个地区的销售额最高？", content)
        self.assertIn("只能使用数据集中真实存在的列名", captured[0][0]["content"])
        self.assertTrue(all("exec(" not in str(message) for message in captured[0]))

        with self.assertRaises(DataPrismError) as context:
            ask_data("销售额最高的是哪里？", self.frame, self.profile, None)
        self.assertIn("建议问题", str(context.exception))

    def test_load_csv_and_xlsx_and_reject_bad_input(self):
        sample = "日期,地区,销售额\n2025-01-01,华东,120\n2025-01-02,华南,80\n"
        frame = load_dataframe("tiny.csv", sample.encode("utf-8"))
        self.assertEqual(["日期", "地区", "销售额"], list(frame.columns))
        self.assertEqual(2, len(frame))
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(frame["日期"]))
        with self.assertRaises(DatasetError):
            load_dataframe("bad.xls", b"dummy")
        with self.assertRaises(DatasetError):
            load_dataframe("empty.csv", b"")
        with self.assertRaises(DatasetError):
            load_dataframe("font.png", b"123")

        # XLSX round-trip via pandas/openpyxl.
        buffer = io.BytesIO()
        frame.to_excel(buffer, index=False)
        loaded = load_dataframe("tiny.xlsx", buffer.getvalue())
        self.assertEqual(2, len(loaded))
        self.assertEqual(["日期", "地区", "销售额"], list(loaded.columns))
        self.assertEqual(1, len(self.store.list()))
        self.assertTrue(self.store.remove(self.item["id"]))
        self.assertFalse(self.store.remove(self.item["id"]))
        with self.assertRaises(KeyError):
            self.store.get(self.item["id"])


if __name__ == "__main__":
    unittest.main()
