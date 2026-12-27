"""Regenerate the polished sample deck deliverables under samples/."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from officeai.slideloom.generate import normalize_deck, outline_deck  # noqa: E402
from officeai.slideloom.render_html import render_html  # noqa: E402
from officeai.slideloom.render_pptx import render_pptx  # noqa: E402
from officeai.storage import read_json  # noqa: E402


def main() -> None:
    out_dir = ROOT / "samples"
    out_dir.mkdir(exist_ok=True)

    sample_raw = read_json(ROOT / "examples" / "slideloom" / "sample_deck.json")
    sample = normalize_deck(sample_raw, theme="aurora", author="OfficeAI Studio", eyebrow="产品与运营团队 · 专题分享")
    sample["meta"]["mode"] = "sample"
    (out_dir / "ai-office-trends-aurora.html").write_text(render_html(sample), encoding="utf-8", newline="\n")
    (out_dir / "ai-office-trends-aurora.pptx").write_bytes(render_pptx(sample))

    markdown = (ROOT / "examples" / "slideloom" / "outline.md").read_text(encoding="utf-8")
    outline = outline_deck(markdown, theme="ink", audience="产品与运营团队", author="OfficeAI Studio", slide_count=9)
    (out_dir / "ai-office-trends-ink.html").write_text(render_html(outline), encoding="utf-8", newline="\n")
    (out_dir / "ai-office-trends-ink.pptx").write_bytes(render_pptx(outline))

    print("Generated samples:")
    for path in sorted(out_dir.glob("ai-office-trends-*")):
        print(f"  {path.name}  {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
