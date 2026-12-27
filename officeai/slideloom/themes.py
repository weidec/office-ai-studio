"""Four designed themes shared by the HTML deck and the PPTX export."""

from __future__ import annotations

from typing import Any


THEMES: dict[str, dict[str, Any]] = {
    "ink": {
        "id": "ink",
        "name": "墨韵",
        "tagline": "纸感 · 编辑风",
        "bg": "#F3ECDF",
        "ink": "#17211C",
        "muted": "#716B5F",
        "line": "#D9D0BE",
        "soft": "#E9DFCC",
        "card": "#FCF8EF",
        "accent": "#D9502E",
        "accent2": "#1F6B5A",
        "on_accent": "#FFF9EF",
        "on_deep": "#FBF4E7",
        "deep": "#16211C",
        "dark": False,
        "head_css": "'Noto Serif SC','Songti SC',STSong,Georgia,serif",
        "body_css": "'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif",
        "head_latin": "Georgia",
        "head_ea": "SimSun",
        "body_pptx": "Microsoft YaHei",
        "backdrop": "#0E1310",
    },
    "aurora": {
        "id": "aurora",
        "name": "极光",
        "tagline": "深色 · 科技感",
        "bg": "#07111E",
        "ink": "#F3F7FC",
        "muted": "#96A9BD",
        "line": "#213349",
        "soft": "#112238",
        "card": "#0E1C30",
        "accent": "#63E6C5",
        "accent2": "#8D9BFF",
        "on_accent": "#03151B",
        "on_deep": "#EFF6FF",
        "deep": "#030A12",
        "dark": True,
        "head_css": "'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif",
        "body_css": "'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif",
        "head_latin": "Segoe UI",
        "head_ea": "Microsoft YaHei",
        "body_pptx": "Microsoft YaHei",
        "backdrop": "#03070D",
    },
    "celadon": {
        "id": "celadon",
        "name": "青瓷",
        "tagline": "清新 · 专业感",
        "bg": "#EAF1EB",
        "ink": "#0F332A",
        "muted": "#5E776D",
        "line": "#C6D8CD",
        "soft": "#D9E7DE",
        "card": "#F9FCF9",
        "accent": "#0D7A60",
        "accent2": "#DD784E",
        "on_accent": "#F5FFF9",
        "on_deep": "#F5FFF9",
        "deep": "#0E3A30",
        "dark": False,
        "head_css": "'Microsoft YaHei','PingFang SC','Segoe UI',sans-serif",
        "body_css": "'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif",
        "head_latin": "Microsoft YaHei",
        "head_ea": "Microsoft YaHei",
        "body_pptx": "Microsoft YaHei",
        "backdrop": "#0A1512",
    },
    "dusk": {
        "id": "dusk",
        "name": "暮金",
        "tagline": "暖调 · 高级感",
        "bg": "#28161E",
        "ink": "#FCF3E6",
        "muted": "#C9ACA3",
        "line": "#4D2F3D",
        "soft": "#3B2230",
        "card": "#34212D",
        "accent": "#F6B45C",
        "accent2": "#FF7D6E",
        "on_accent": "#24131A",
        "on_deep": "#FCF3E6",
        "deep": "#1A0D14",
        "dark": True,
        "head_css": "Georgia,'Noto Serif SC','Songti SC',STSong,serif",
        "body_css": "'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif",
        "head_latin": "Georgia",
        "head_ea": "SimSun",
        "body_pptx": "Microsoft YaHei",
        "backdrop": "#0D0609",
    },
}


def get_theme(theme_id: str | None) -> dict[str, Any]:
    return THEMES.get(str(theme_id or "ink"), THEMES["ink"])


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def mix(color_a: str, color_b: str, t: float) -> str:
    """Blend two hex colors; t=0 → a, t=1 → b."""

    a = _rgb(color_a)
    b = _rgb(color_b)
    t = max(0.0, min(1.0, t))
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def css_variables(theme: dict[str, Any]) -> str:
    """A CSS custom-property block for the standalone HTML deck."""

    bg = theme["bg"]
    accent = theme["accent"]
    accent2 = theme["accent2"]
    return (
        ":root{"
        f"--bg:{bg};--ink:{theme['ink']};--muted:{theme['muted']};--line:{theme['line']};"
        f"--soft:{theme['soft']};--card:{theme['card']};--accent:{accent};--accent2:{accent2};"
        f"--on-accent:{theme['on_accent']};--on-deep:{theme.get('on_deep', '#F7F4EC')};"
        f"--deep:{theme['deep']};--backdrop:{theme['backdrop']};"
        f"--accent-faint:{mix(accent, bg, 0.82)};--accent-faint2:{mix(accent2, bg, 0.84)};"
        f"--accent-soft:{mix(accent, bg, 0.30)};--accent2-soft:{mix(accent2, bg, 0.30)};"
        f"--head:{theme['head_css']};--body:{theme['body_css']};"
        f"--shadow:0 40px 110px rgba(0,0,0,.42);"
        "}"
    )
