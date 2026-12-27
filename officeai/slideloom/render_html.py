"""Render a deck as a standalone, keyboard-driven HTML presentation."""

from __future__ import annotations

import html
from typing import Any

from .themes import css_variables, get_theme


def _e(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _n(value: Any) -> str:
    return _e(value).replace("\n", "<br>")


def _size(text: str, bands: list[tuple[int, int]], default: int) -> int:
    length = len((text or "").strip())
    for cutoff, size in bands:
        if length <= cutoff:
            return size
    return default


def _cover_size(text: str) -> int:
    return _size(text, [(8, 112), (13, 98), (18, 86), (24, 74), (32, 64)], 54)


def _h2_size(text: str) -> int:
    return _size(text, [(12, 58), (18, 52), (26, 46)], 40)


def _section_size(text: str) -> int:
    return _size(text, [(10, 104), (16, 92), (22, 80), (30, 68)], 58)


def _folio(index: int, total: int) -> str:
    return f'<div class="folio"><b>{index + 1:02d}</b><span>/</span>{total:02d}</div>'


def _eyebrow(text: str, cls: str = "eyebrow") -> str:
    text = (text or "").strip()
    return f'<div class="{cls}">{_e(text)}</div>' if text else ""


def _render_cover(slide: dict[str, Any], index: int, total: int, deck: dict[str, Any]) -> str:
    eyebrow = slide.get("eyebrow") or deck.get("eyebrow") or "PRESENTATION"
    subtitle = slide.get("subtitle") or ""
    author = deck.get("author") or ""
    foot_left = _e(author) if author else "OFFICEAI · SLIDELOOM"
    return f"""
<section class="slide cover" data-index="{index}">
  <div class="orb orb-a"></div>
  <div class="orb orb-b"></div>
  <div class="cover-grid"></div>
  <div class="cover-inner">
    <div class="cover-top">
      <div class="cover-eyebrow"><span class="eyebrow-dot"></span>{_e(eyebrow)}</div>
      <div class="cover-edition">{total:02d} SLIDES</div>
    </div>
    <div class="cover-main">
      <h1 style="font-size:{_cover_size(str(slide.get('title') or ''))}px">{_n(slide.get('title'))}</h1>
      {f'<p class="cover-sub">{_n(subtitle)}</p>' if subtitle else ''}
    </div>
    <div class="cover-foot">
      <span>{foot_left}</span>
      <span class="cover-foot-right">SLIDELOOM · AI PRESENTATION STUDIO</span>
    </div>
  </div>
</section>"""


def _render_section(slide: dict[str, Any], index: int, total: int) -> str:
    number = str(slide.get("number") or f"{index:02d}").strip()
    title = str(slide.get("title") or "章节").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    return f"""
<section class="slide section" data-index="{index}">
  <div class="section-orb"></div>
  <div class="section-no">{_e(number)}</div>
  <div class="section-inner">
    {_eyebrow(slide.get('eyebrow') or 'SECTION ' + number, 'eyebrow section-eyebrow')}
    <h2 style="font-size:{_section_size(title)}px">{_n(title)}</h2>
    {f'<p class="section-sub">{_n(subtitle)}</p>' if subtitle else ''}
  </div>
  {_folio(index, total)}
</section>"""


def _render_bullets(slide: dict[str, Any], index: int, total: int) -> str:
    bullets = slide.get("bullets") or []
    title = str(slide.get("title") or "").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    items = "".join(
        f'<li><span class="no">{number:02d}</span><span class="txt">{_n(item)}</span></li>'
        for number, item in enumerate(bullets, start=1)
    )
    list_class = "bullets many" if len(bullets) >= 5 else ("bullets few" if len(bullets) <= 2 else "bullets")
    return f"""
<section class="slide content bullets-slide" data-index="{index}">
  <div class="content-inner">
    {_eyebrow(slide.get('eyebrow') or 'KEY POINTS')}
    <h2 style="font-size:{_h2_size(title)}px">{_n(title)}</h2>
    {f'<p class="sub">{_n(subtitle)}</p>' if subtitle else ''}
    <ol class="{list_class}">{items}</ol>
  </div>
  {_folio(index, total)}
</section>"""


def _render_cards(slide: dict[str, Any], index: int, total: int) -> str:
    cards = slide.get("cards") or []
    cols = max(1, min(4, len(cards)))
    title = str(slide.get("title") or "").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    markup = []
    for number, card in enumerate(cards, start=1):
        body = f'<p>{_n(card.get("body"))}</p>' if card.get("body") else ""
        markup.append(
            f'<article class="card"><div class="card-idx">{number:02d}</div>'
            f'<h3>{_n(card.get("title"))}</h3>{body}</article>'
        )
    return f"""
<section class="slide content cards-slide" data-index="{index}">
  <div class="content-inner">
    {_eyebrow(slide.get('eyebrow') or 'FRAMEWORK')}
    <h2 style="font-size:{_h2_size(title)}px">{_n(title)}</h2>
    {f'<p class="sub">{_n(subtitle)}</p>' if subtitle else ''}
    <div class="cards cols-{cols}" style="--cols:{cols}">{''.join(markup)}</div>
  </div>
  {_folio(index, total)}
</section>"""


def _render_stats(slide: dict[str, Any], index: int, total: int) -> str:
    stats = slide.get("stats") or []
    title = str(slide.get("title") or "").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    markup = []
    for number, stat in enumerate(stats, start=1):
        value = str(stat.get("value") or "")
        size = _size(value, [(3, 118), (5, 100), (7, 80)], 64)
        markup.append(
            f'<div class="stat"><div class="stat-value" style="font-size:{size}px">{_n(value)}</div>'
            f'<div class="stat-label">{_n(stat.get("label"))}</div></div>'
        )
    return f"""
<section class="slide content stats-slide" data-index="{index}">
  <div class="content-inner">
    {_eyebrow(slide.get('eyebrow') or 'BY THE NUMBERS')}
    <h2 style="font-size:{_h2_size(title)}px">{_n(title)}</h2>
    {f'<p class="sub">{_n(subtitle)}</p>' if subtitle else ''}
    <div class="stats">{''.join(markup)}</div>
  </div>
  {_folio(index, total)}
</section>"""


def _render_quote(slide: dict[str, Any], index: int, total: int) -> str:
    quote = str(slide.get("quote") or "").strip()
    attribution = str(slide.get("attribution") or "").strip()
    title = str(slide.get("title") or "").strip()
    return f"""
<section class="slide quote-slide" data-index="{index}">
  <div class="quote-glow"></div>
  <div class="quote-inner">
    {_eyebrow(title or slide.get('eyebrow') or 'IN THEIR WORDS')}
    <div class="qmark">“</div>
    <blockquote>{_n(quote)}</blockquote>
    {f'<div class="who">— {_e(attribution)}</div>' if attribution else ''}
  </div>
  {_folio(index, total)}
</section>"""


def _render_timeline(slide: dict[str, Any], index: int, total: int) -> str:
    steps = slide.get("timeline") or []
    cols = max(1, min(5, len(steps)))
    title = str(slide.get("title") or "").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    markup = []
    for number, step in enumerate(steps, start=1):
        body = f'<div class="tl-body">{_n(step.get("body"))}</div>' if step.get("body") else ""
        markup.append(
            f'<div class="tl-item"><div class="tl-dot">{number:02d}</div>'
            f'<div class="tl-label">{_n(step.get("label"))}</div>'
            f'<div class="tl-title">{_n(step.get("title"))}</div>{body}</div>'
        )
    return f"""
<section class="slide content timeline-slide" data-index="{index}">
  <div class="content-inner">
    {_eyebrow(slide.get('eyebrow') or 'ROADMAP')}
    <h2 style="font-size:{_h2_size(title)}px">{_n(title)}</h2>
    {f'<p class="sub">{_n(subtitle)}</p>' if subtitle else ''}
    <div class="timeline" style="--steps:{cols}">{''.join(markup)}</div>
  </div>
  {_folio(index, total)}
</section>"""


def _render_closing(slide: dict[str, Any], index: int, total: int) -> str:
    title = str(slide.get("title") or "谢谢").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    eyebrow = str(slide.get("eyebrow") or "THANK YOU").strip()
    title_size = 132 if len(title) <= 4 else _size(title, [(8, 96), (14, 78)], 62)
    return f"""
<section class="slide closing" data-index="{index}">
  <div class="orb orb-a closing-orb-a"></div>
  <div class="orb orb-b closing-orb-b"></div>
  <div class="closing-inner">
    {_eyebrow(eyebrow, 'eyebrow closing-eyebrow')}
    <h2 style="font-size:{title_size}px">{_n(title)}</h2>
    {f'<p class="closing-sub">{_n(subtitle)}</p>' if subtitle else ''}
    <div class="closing-line"></div>
  </div>
</section>"""


_RENDERERS = {
    "cover": None,
    "section": _render_section,
    "bullets": _render_bullets,
    "cards": _render_cards,
    "stats": _render_stats,
    "quote": _render_quote,
    "timeline": _render_timeline,
    "closing": _render_closing,
}


_CSS = r"""
__THEME_VARS__
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{background:var(--backdrop);color:var(--ink);font-family:var(--body);overflow:hidden;
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
button{font:inherit}
.deck{position:fixed;inset:0;background:
  radial-gradient(1100px 700px at 86% -14%, rgba(255,255,255,.055), transparent 62%),var(--backdrop)}
.stage-wrap{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}
.stage{position:relative;width:1280px;height:720px;flex:none;transform-origin:center center;
  border-radius:5px;box-shadow:var(--shadow)}
.slide{position:absolute;inset:0;width:1280px;height:720px;overflow:hidden;display:none;
  background:var(--bg);color:var(--ink);border-radius:4px}
.slide.active{display:block;animation:reveal .5s cubic-bezier(.22,.8,.24,1) both}
@keyframes reveal{from{opacity:0;transform:translateY(9px) scale(.998)}to{opacity:1;transform:none}}
.eyebrow{display:flex;align-items:center;gap:14px;margin-bottom:20px;color:var(--accent);
  font-family:var(--body);font-size:15px;font-weight:700;letter-spacing:.19em;text-transform:uppercase}
.eyebrow::before{content:"";width:34px;height:2px;border-radius:9px;background:var(--accent);display:block}
h1,h2,h3{font-family:var(--head);font-weight:700;margin:0;letter-spacing:-.02em}
.folio{position:absolute;right:58px;bottom:34px;display:flex;gap:7px;align-items:baseline;
  font-family:var(--body);font-size:13px;letter-spacing:.12em;color:var(--muted);opacity:.85}
.folio b{font-weight:700;color:var(--ink)}
.folio span{opacity:.45}
.content-inner{position:relative;z-index:2;height:100%;padding:72px 86px 68px}
.content h2{line-height:1.17;max-width:1080px}
.content .sub{margin:14px 0 0;max-width:900px;color:var(--muted);font-size:20px;line-height:1.6}
.content::after{content:"";position:absolute;right:-150px;top:-210px;width:520px;height:520px;
  border-radius:50%;background:radial-gradient(circle,var(--accent-faint) 0%,transparent 68%);
  opacity:.95;pointer-events:none}

/* cover */
.cover{background:var(--bg)}
.cover-inner{position:absolute;inset:0;z-index:4;padding:66px 92px 58px;display:flex;flex-direction:column;justify-content:space-between}
.cover-top{display:flex;justify-content:space-between;align-items:center;color:var(--muted);
  font-size:14px;font-weight:600;letter-spacing:.18em;text-transform:uppercase}
.cover-eyebrow{display:flex;align-items:center;gap:14px;color:var(--accent)}
.eyebrow-dot{width:9px;height:9px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 5px var(--accent-faint)}
.cover-edition{font-size:12px;letter-spacing:.24em;color:var(--muted)}
.cover-main{max-width:1090px;margin-top:auto;margin-bottom:auto;padding-top:8px}
.cover h1{line-height:1.07;letter-spacing:-.035em;text-wrap:balance}
.cover-sub{max-width:810px;margin:28px 0 0;color:var(--muted);font-size:25px;line-height:1.62}
.cover-foot{display:flex;justify-content:space-between;align-items:center;color:var(--muted);
  font-size:13px;font-weight:600;letter-spacing:.14em}
.cover-foot-right{opacity:.68;font-size:11px;letter-spacing:.2em}
.orb{position:absolute;border-radius:50%;z-index:2;pointer-events:none}
.orb-a{width:600px;height:600px;right:-210px;top:-265px;
  background:radial-gradient(circle at 42% 48%,var(--accent) 0%,var(--accent-soft) 30%,transparent 68%);opacity:.9}
.orb-b{width:380px;height:380px;right:110px;bottom:-210px;
  background:radial-gradient(circle at 45% 45%,var(--accent2) 0%,var(--accent-faint2) 36%,transparent 70%);opacity:.78}
.cover-grid{position:absolute;inset:0;z-index:1;opacity:.55;
  background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);
  background-size:72px 72px;
  -webkit-mask-image:linear-gradient(115deg,transparent 0%,rgba(0,0,0,.65) 55%,rgba(0,0,0,.15) 100%);
  mask-image:linear-gradient(115deg,transparent 0%,rgba(0,0,0,.65) 55%,rgba(0,0,0,.15) 100%)}

/* bullets */
.bullets{list-style:none;margin:44px 0 0;padding:0;display:flex;flex-direction:column;max-width:1100px}
.bullets li{display:flex;gap:22px;align-items:flex-start;padding:15px 0;font-size:29px;line-height:1.43;font-weight:500}
.bullets li + li{border-top:1px solid var(--line)}
.bullets .no{flex:none;width:48px;padding-top:6px;color:var(--accent);font-family:var(--head);
  font-size:19px;font-weight:700;letter-spacing:.04em}
.bullets .txt{max-width:1010px}
.bullets.many li{font-size:23px;line-height:1.43;padding:12px 0;gap:17px}
.bullets.few li{font-size:33px;padding:19px 0}
.bullets.many .no{font-size:16px;width:38px;padding-top:4px}

/* cards */
.cards{display:grid;grid-template-columns:repeat(var(--cols),minmax(0,1fr));gap:20px;margin-top:42px}
.card{position:relative;min-height:286px;display:flex;flex-direction:column;padding:29px 27px 26px;
  border:1px solid var(--line);border-radius:18px;background:var(--card);
  box-shadow:0 20px 46px rgba(0,0,0,.06)}
.card::before{content:"";display:block;width:34px;height:4px;margin-bottom:25px;border-radius:99px;background:var(--accent)}
.card-idx{position:absolute;right:25px;top:27px;color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.15em}
.card h3{font-size:27px;line-height:1.28;margin-bottom:12px}
.card p{margin:0;color:var(--muted);font-size:18px;line-height:1.66}
.cards.cols-4 .card{padding:25px 22px 24px;min-height:300px}
.cards.cols-4 .card h3{font-size:23px}
.cards.cols-4 .card p{font-size:16.5px;line-height:1.62}
.cards.cols-2 .card{padding:36px 36px 32px;min-height:290px}
.cards.cols-2 .card h3{font-size:31px}
.cards.cols-2 .card p{font-size:20px}

/* stats */
.stats{display:flex;gap:24px;margin-top:58px}
.stat{flex:1;padding:26px 30px 28px;border-left:2px solid var(--accent);border-radius:0 18px 18px 0;
  background:linear-gradient(100deg,var(--soft) 0%,var(--bg) 90%)}
.stat:nth-child(2){border-left-color:var(--accent2)}
.stat:nth-child(3){border-left-color:var(--muted)}
.stat-value{font-family:var(--head);font-weight:700;line-height:1.05;letter-spacing:-.035em;color:var(--accent)}
.stat:nth-child(2) .stat-value{color:var(--accent2)}
.stat-label{margin-top:14px;color:var(--muted);font-size:20px;line-height:1.55;max-width:290px}

/* quote */
.quote-slide{background:var(--soft)}
.quote-glow{position:absolute;right:-100px;bottom:-260px;width:620px;height:620px;border-radius:50%;
  background:radial-gradient(circle,var(--accent-faint2),transparent 69%);opacity:.9}
.quote-inner{position:relative;z-index:2;height:100%;padding:84px 118px 72px;display:flex;flex-direction:column;justify-content:center}
.quote-slide .eyebrow{margin-bottom:24px}
.qmark{height:64px;color:var(--accent);font-family:Georgia,"Times New Roman",serif;font-size:160px;line-height:.72;font-weight:700}
.quote-slide blockquote{margin:18px 0 0;max-width:1020px;font-family:var(--head);font-size:46px;line-height:1.47;
  font-weight:600;letter-spacing:-.015em}
.quote-slide .who{margin-top:32px;color:var(--muted);font-size:19px;letter-spacing:.06em}

/* timeline */
.timeline{display:grid;grid-template-columns:repeat(var(--steps),minmax(0,1fr));gap:22px;margin-top:64px;position:relative}
.timeline::before{content:"";position:absolute;left:2px;right:2px;top:18px;height:1px;background:var(--line)}
.tl-item{position:relative;min-width:0}
.tl-dot{position:relative;z-index:1;display:flex;align-items:center;justify-content:center;width:37px;height:37px;
  border:2px solid var(--accent);border-radius:50%;background:var(--bg);color:var(--accent);
  font-size:13px;font-weight:700;letter-spacing:.04em;margin-bottom:23px}
.tl-label{color:var(--accent);font-size:13px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;margin-bottom:7px}
.tl-title{font-family:var(--head);font-size:25px;font-weight:700;line-height:1.32;margin-bottom:9px}
.tl-body{color:var(--muted);font-size:17px;line-height:1.64}
.timeline-slide .content-inner{padding-bottom:58px}

/* section divider */
.section{background:var(--accent);color:var(--on-accent)}
.section-orb{position:absolute;left:-220px;bottom:-290px;width:650px;height:650px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.15),transparent 68%)}
.section-no{position:absolute;right:42px;bottom:-68px;z-index:1;font-family:var(--head);font-weight:700;font-size:350px;
  line-height:1;letter-spacing:-.07em;color:var(--on-accent);opacity:.13;pointer-events:none}
.section-inner{position:relative;z-index:2;height:100%;padding:94px 96px 80px;display:flex;flex-direction:column;justify-content:center}
.section .eyebrow{color:var(--on-accent);opacity:.8}
.section .eyebrow::before{background:var(--on-accent)}
.section h2{line-height:1.1;max-width:960px;letter-spacing:-.03em}
.section-sub{max-width:760px;margin:26px 0 0;font-size:23px;line-height:1.6;opacity:.82}
.section .folio{color:var(--on-accent);opacity:.58}
.section .folio b{color:var(--on-accent)}

/* closing */
.closing{background:var(--deep);color:var(--on-deep)}
.closing-inner{position:absolute;inset:0;z-index:3;padding:92px 96px 68px;display:flex;flex-direction:column;justify-content:center}
.closing .eyebrow{color:var(--accent);margin-bottom:22px}
.closing h2{color:var(--on-deep);font-weight:700;line-height:1.07;letter-spacing:-.04em}
.closing-sub{color:var(--on-deep);opacity:.7;margin:24px 0 0;font-size:24px;letter-spacing:.04em}
.closing-line{width:72px;height:3px;border-radius:99px;background:var(--accent);margin-top:40px}
.closing-orb-a{right:-170px;top:-210px;width:620px;height:620px;opacity:.7}
.closing-orb-b{left:auto;right:130px;bottom:-250px;width:420px;height:420px;opacity:.55}

/* HUD */
.hud{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:50;display:flex;align-items:center;gap:4px;
  padding:6px 8px;border:1px solid rgba(255,255,255,.13);border-radius:99px;
  background:rgba(8,12,11,.68);color:#F6F2E8;box-shadow:0 16px 40px rgba(0,0,0,.28);
  -webkit-backdrop-filter:blur(16px);backdrop-filter:blur(16px)}
.hud button{appearance:none;border:0;background:transparent;color:inherit;cursor:pointer;border-radius:99px;
  min-width:36px;height:36px;padding:0 12px;font-size:14px;transition:background .18s}
.hud button:hover{background:rgba(255,255,255,.11)}
.hud button:focus-visible{outline:2px solid #FFD18A;outline-offset:2px}
#counter{min-width:76px;text-align:center;font-size:13px;letter-spacing:.09em;color:rgba(246,242,232,.8);
  font-variant-numeric:tabular-nums}
.hud-sep{width:1px;height:18px;background:rgba(255,255,255,.16);margin:0 5px}
.progress{position:fixed;left:0;right:0;bottom:0;height:2px;z-index:60;background:rgba(255,255,255,.08)}
#progress-fill{height:100%;width:0;background:linear-gradient(90deg,var(--accent),var(--accent2));transition:width .25s ease}
body.fullscreen .hud{opacity:.35}
body.fullscreen .hud:hover{opacity:1}
@media (max-width:720px){.hud{bottom:12px}.hud button{padding:0 9px}#counter{min-width:62px}}
@media print{
  html,body{height:auto;overflow:visible;background:white}
  .hud,.progress{display:none!important}
  .deck{position:static;background:none}
  .stage-wrap{position:static;display:block}
  .stage{transform:none!important;box-shadow:none;width:1280px;height:auto;border-radius:0}
  .slide{display:block!important;position:relative;animation:none!important;page-break-after:always;break-after:page;border-radius:0}
  @page{size:1280px 720px;margin:0}
}
"""


_JS = r"""
(function(){
  var slides = Array.prototype.slice.call(document.querySelectorAll('.slide'));
  var stage = document.getElementById('stage');
  var counter = document.getElementById('counter');
  var progress = document.getElementById('progress-fill');
  var current = 0;
  function pad(n){ return n < 10 ? '0' + n : String(n); }
  function fit(){
    var padX = window.innerWidth < 720 ? 16 : 56;
    var padY = window.innerWidth < 720 ? 72 : 96;
    var scale = Math.min((window.innerWidth - padX * 2) / 1280, (window.innerHeight - padY) / 720);
    stage.style.transform = 'scale(' + Math.max(0.15, scale) + ')';
  }
  function show(index, push){
    current = Math.max(0, Math.min(slides.length - 1, index));
    slides.forEach(function(slide, i){ slide.classList.toggle('active', i === current); });
    counter.textContent = pad(current + 1) + ' / ' + pad(slides.length);
    progress.style.width = ((current + 1) / slides.length * 100) + '%';
    if(push){ try{ history.replaceState(null, '', '#slide-' + (current + 1)); }catch(e){} }
  }
  function next(){ show(current + 1, true); }
  function prev(){ show(current - 1, true); }
  var match = /#slide-(\d+)/.exec(location.hash || '');
  show(match ? parseInt(match[1], 10) - 1 : 0, false);
  fit();
  window.addEventListener('resize', fit);
  window.addEventListener('hashchange', function(){
    var next = /#slide-(\d+)/.exec(location.hash || '');
    if(next){ show(parseInt(next[1], 10) - 1, false); }
  });
  document.getElementById('next').addEventListener('click', next);
  document.getElementById('prev').addEventListener('click', prev);
  document.getElementById('fullscreen').addEventListener('click', function(){
    if(document.fullscreenElement){ document.exitFullscreen(); }
    else if(document.documentElement.requestFullscreen){ document.documentElement.requestFullscreen().catch(function(){}); }
  });
  document.addEventListener('fullscreenchange', function(){
    document.body.classList.toggle('fullscreen', !!document.fullscreenElement);
    fit();
    if(!document.fullscreenElement){ document.getElementById('fullscreen').textContent = '全屏'; }
    else { document.getElementById('fullscreen').textContent = '退出全屏'; }
  });
  document.addEventListener('keydown', function(event){
    if(event.target && /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)) return;
    if(event.key === 'ArrowRight' || event.key === 'PageDown' || event.key === ' '){ event.preventDefault(); next(); }
    else if(event.key === 'ArrowLeft' || event.key === 'PageUp'){ event.preventDefault(); prev(); }
    else if(event.key === 'Home'){ event.preventDefault(); show(0, true); }
    else if(event.key === 'End'){ event.preventDefault(); show(slides.length - 1, true); }
    else if(event.key === 'f' || event.key === 'F'){ document.getElementById('fullscreen').click(); }
  });
  var touchX = null;
  document.addEventListener('touchstart', function(e){ touchX = e.changedTouches[0].clientX; }, {passive:true});
  document.addEventListener('touchend', function(e){
    if(touchX === null) return;
    var dx = e.changedTouches[0].clientX - touchX;
    if(Math.abs(dx) > 60){ if(dx < 0){ next(); } else { prev(); } }
    touchX = null;
  }, {passive:true});
})();
"""


def render_html(deck: dict[str, Any]) -> str:
    """Return a complete standalone HTML document for ``deck``."""

    theme = get_theme(deck.get("theme"))
    slides = deck.get("slides") or []
    total = len(slides)
    rendered: list[str] = []
    for index, slide in enumerate(slides):
        layout = slide.get("layout") or "bullets"
        if layout == "cover":
            rendered.append(_render_cover(slide, index, total, deck))
        elif layout == "closing":
            rendered.append(_render_closing(slide, index, total))
        else:
            renderer = _RENDERERS.get(layout, _render_bullets)
            rendered.append(renderer(slide, index, total))  # type: ignore[misc]
    title = _e(deck.get("title") or "SlideLoom 演示")
    theme_name = _e(theme.get("name") or "")
    body = "\n".join(rendered)
    css = _CSS.replace("__THEME_VARS__", css_variables(theme))
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="OfficeAI SlideLoom">
<title>{title} · {theme_name}</title>
<style>{css}</style>
</head>
<body class="deck">
  <div class="stage-wrap">
    <div class="stage" id="stage" aria-label="演示文稿">
{body}
    </div>
  </div>
  <nav class="hud" aria-label="幻灯片导航">
    <button id="prev" type="button" aria-label="上一页">←</button>
    <span id="counter">01 / {total:02d}</span>
    <button id="next" type="button" aria-label="下一页">→</button>
    <span class="hud-sep"></span>
    <button id="fullscreen" type="button">全屏</button>
  </nav>
  <div class="progress"><div id="progress-fill"></div></div>
  <script>{_JS}</script>
</body>
</html>
"""
