#!/usr/bin/env python3
"""Gera os SVGs do README de perfil de @alvezclari em dois temas.

hanami   -> tema claro do GitHub (fundo creme, dia de florada)
yozakura -> tema escuro do GitHub (fundo vinho, noite com lanternas)

Uso:
  python tools/build_assets.py            # gera tudo
  python tools/build_assets.py --only florada

A florada de contribuições lê a API GraphQL do GitHub usando a variável
GITHUB_TOKEN (no GitHub Actions ela já existe). Sem token, gera uma prévia
com dados de exemplo e avisa isso no próprio desenho.
"""
import argparse
import base64
import io
import re
import datetime as dt
import json
import math
import os
import random
import urllib.request
from pathlib import Path

USER = "alvezclari"
OUT = Path(__file__).resolve().parent.parent / "assets"

SERIF = "'Bricolage Grotesque', Inter, sans-serif"
SANS = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"

THEMES = {
    "hanami": dict(
        bg0="#fbf6f0", bg1="#f3e3e0", ink="#3a0d14", soft="#8d5057", accent="#b0465c",
        line="#e6d3cf", card="#fffaf6", pill="#ffffff",
        bark0="#6e3d30", bark1="#3d1d17",
        petal=("#c94a6c", "#f2a9bb", "#fde6eb", "#fffaf8"),
        # pouca atividade em creme, muita em vinho
        levels=("#e9dcd3", "#ead2bf", "#d79aa5", "#a4505f", "#6a1b26"),
    ),
    "yozakura": dict(
        bg0="#2a0a10", bg1="#6a1b26", ink="#f6f1ea", soft="#d3bbb9", accent="#f0a7b9",
        line="#5a2430", card="#3d0f19", pill="#56192a",
        bark0="#4a2620", bark1="#1c0907",
        petal=("#d24d73", "#f2a9bb", "#fde6eb", "#fff8f6"),
        # à noite as flores fortes brilham como se fossem iluminadas pelas lanternas
        levels=("#4e1a25", "#7a3340", "#b0646f", "#e8a5b0", "#f6f1ea"),
    ),
}

PETAL = "M0 0C-11-4-13.5-16-5.5-21.5L0-17.5L5.5-21.5C13.5-16 11-4 0 0Z"


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def flower_defs(t, pid="f"):
    """Flor de cerejeira com gradiente, estames e miolo."""
    c0, c1, c2, c3 = t["petal"]
    petals = "".join(f'<use href="#{pid}p" transform="rotate({a})"/>' for a in (0, 72, 144, 216, 288))
    stamens = "".join(
        f'<path d="M0 0L{8*math.sin(math.radians(a)):.1f} {-8*math.cos(math.radians(a)):.1f}"/>'
        for a in range(0, 360, 36))
    dots = "".join(
        f'<circle cx="{8*math.sin(math.radians(a)):.1f}" cy="{-8*math.cos(math.radians(a)):.1f}" r="1.2"/>'
        for a in range(0, 360, 36))
    return (
        f'<radialGradient id="{pid}g" cx="0" cy="0" r="22" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{c0}"/><stop offset=".3" stop-color="{c1}"/>'
        f'<stop offset=".7" stop-color="{c2}"/><stop offset="1" stop-color="{c3}"/></radialGradient>'
        f'<path id="{pid}p" d="{PETAL}" fill="url(#{pid}g)" stroke="rgba(200,90,120,.35)" stroke-width=".6"/>'
        f'<g id="{pid}">{petals}<g stroke="#d24d73" stroke-width=".8">{stamens}</g>'
        f'<g fill="#f5c26b">{dots}</g><circle r="3.2" fill="#c2405f"/></g>'
        f'<g id="{pid}b"><path d="M0-11C5-8 5-2 0 0C-5-2-5-8 0-11Z" fill="#ec8aa3"/>'
        f'<path d="M0 0C3-1 4-4 2.5-6M0 0C-3-1-4-4-2.5-6" stroke="#5e3326" stroke-width="1.4" fill="none"/></g>'
    )


def bezier(p0, p1, p2, p3, n=60):
    pts = []
    for i in range(n + 1):
        u = i / n
        a, b, c, d = (1-u)**3, 3*u*(1-u)**2, 3*u*u*(1-u), u**3
        pts.append((a*p0[0]+b*p1[0]+c*p2[0]+d*p3[0], a*p0[1]+b*p1[1]+c*p2[1]+d*p3[1]))
    return pts


def taper(pts, w0, w1, grad):
    """Galho que afina: polígono em volta da curva, com brilho na borda de cima."""
    left, right, hi = [], [], []
    n = len(pts) - 1
    for i, (x, y) in enumerate(pts):
        a = pts[max(0, i-1)]
        b = pts[min(n, i+1)]
        tx, ty = b[0]-a[0], b[1]-a[1]
        m = math.hypot(tx, ty) or 1
        nx, ny = -ty/m, tx/m
        w = (w0 + (w1-w0) * (i/n) ** .8) * (1 + .06*math.sin(i*.7))
        left.append(f"{x+nx*w/2:.1f} {y+ny*w/2:.1f}")
        right.insert(0, f"{x-nx*w/2:.1f} {y-ny*w/2:.1f}")
        up = -1 if ny > 0 else 1
        hi.append(f"{x+nx*w*.3*up:.1f} {y+ny*w*.3*up:.1f}")
    return (f'<path d="M{"L".join(left)}L{"L".join(right)}Z" fill="url(#{grad})"/>'
            f'<path d="M{"L".join(hi)}" fill="none" stroke="rgba(214,160,135,.4)" '
            f'stroke-width="{max(.8, w0*.09):.1f}" stroke-linecap="round"/>')


def branch_art(t, rnd, glow):
    """Galho diagonal no lado direito do hero, com flores e botões."""
    main = bezier((1230, -20), (1080, 130), (900, 200), (680, 412))
    twigs = [bezier(main[18], (1000, 40), (960, 20), (930, 18), 20),
             bezier(main[34], (980, 260), (1040, 300), (1110, 330), 20),
             bezier(main[46], (780, 230), (730, 200), (690, 210), 20)]
    out = [taper(main, 26, 8, "bark")] + [taper(tw, 9, 2.5, "bark") for tw in twigs]
    spots = []
    for curve, step in ((main, 5), *((tw, 5) for tw in twigs)):
        for i in range(2, len(curve), step):
            x, y = curve[i]
            for _ in range(2):
                fx, fy = x + rnd.uniform(-26, 26), y + rnd.uniform(-24, 20)
                if any(math.hypot(fx-a, fy-b) < 30 for a, b, _s in spots):
                    continue
                spots.append((fx, fy, rnd.uniform(.75, 1.15)))
    flowers = []
    for x, y, s in spots:
        if rnd.random() < .22:
            flowers.append(f'<use href="#fb" transform="translate({x:.1f} {y:.1f}) rotate({rnd.randint(-60, 60)}) scale({s+.3:.2f})"/>')
        else:
            flowers.append(f'<use href="#f" transform="translate({x:.1f} {y:.1f}) rotate({rnd.randint(0, 72)}) scale({s:.2f})"/>')
    filt = ' filter="url(#glow)"' if glow else ""
    return "".join(out) + f'<g{filt}>{"".join(flowers)}</g>'


def petals_rain(rnd, colors, n=14, w=1200, h=400, x0=300, size=(.35, .6), alpha=.85):
    css, els = [], []
    for i in range(n):
        x = rnd.uniform(x0, w + 100)
        dur = rnd.uniform(9, 15)
        delay = -rnd.uniform(0, dur)
        dx = -rnd.uniform(120, 320)
        rot = rnd.choice((-1, 1)) * rnd.randint(200, 520)
        css.append(f"@keyframes p{i}{{from{{transform:translate({x:.0f}px,-30px) rotate(0)}}"
                   f"to{{transform:translate({x+dx:.0f}px,{h+40}px) rotate({rot}deg)}}}}"
                   f".p{i}{{animation:p{i} {dur:.1f}s linear {delay:.1f}s infinite}}")
        s = rnd.uniform(*size)
        els.append(f'<g class="p{i}"><path d="{PETAL}" transform="scale({s:.2f})" '
                   f'fill="{rnd.choice(colors)}" opacity="{alpha}"/></g>')
    return "".join(css), "".join(els)


SHOW_CV = True  # mude para True quando o currículo em PDF estiver no repositório
BUTTONS = [  # (rótulo, ícone, x, largura) — x/largura definem também o recorte de cada link
    ("E-mail", "mail", 64, 132), ("LinkedIn", "in", 210, 146)] + ([("Currículo", "pdf", 370, 156)] if SHOW_CV else []) + [("Portfólio", "web", 540 if SHOW_CV else 370, 160)]
HERO_H, SPLIT = 400, 284


def hero_button(t, night, label, icon, x, w, y=300):
    bg, fg = ("#f6f1ea", "#3a0d14") if night else ("#6a1b26", "#f6f1ea")
    cx, cy = x + 26, y + 23
    if icon == "mail":
        ic = (f'<rect x="{cx-9}" y="{cy-6.5}" width="18" height="13" rx="2" fill="none" stroke="{fg}" stroke-width="1.8"/>'
              f'<path d="M{cx-8} {cy-5}L{cx} {cy+1}L{cx+8} {cy-5}" fill="none" stroke="{fg}" stroke-width="1.8"/>')
    elif icon == "in":
        ic = (f'<rect x="{cx-9}" y="{cy-9}" width="18" height="18" rx="3.5" fill="{fg}"/>'
              f'<text x="{cx}" y="{cy+5}" text-anchor="middle" font-size="12.5" font-weight="700" fill="{bg}">in</text>')
    elif icon == "pdf":
        ic = (f'<path d="M{cx-7} {cy-9}H{cx+3}L{cx+8} {cy-4}V{cy+9}H{cx-7}Z" fill="none" stroke="{fg}" stroke-width="1.8" stroke-linejoin="round"/>'
              f'<path d="M{cx+3} {cy-9}V{cy-4}H{cx+8}M{cx-3} {cy+1}H{cx+4}M{cx-3} {cy+5}H{cx+4}" fill="none" stroke="{fg}" stroke-width="1.5"/>')
    else:  # globo, para o portfólio
        ic = (f'<circle cx="{cx}" cy="{cy}" r="9" fill="none" stroke="{fg}" stroke-width="1.8"/>'
              f'<path d="M{cx-9} {cy}H{cx+9}M{cx} {cy-9}C{cx-5} {cy-4} {cx-5} {cy+4} {cx} {cy+9}M{cx} {cy-9}C{cx+5} {cy-4} {cx+5} {cy+4} {cx} {cy+9}" fill="none" stroke="{fg}" stroke-width="1.5"/>')
    return (f'<rect x="{x}" y="{y}" width="{w}" height="46" rx="23" fill="{bg}"/>{ic}'
            f'<text x="{x+46}" y="{y+29}" font-size="16" font-weight="600" fill="{fg}">{label} ↗</text>')


def hero(theme, vb=(0, 0, 1200, HERO_H)):
    t = THEMES[theme]
    rnd = random.Random(42)
    night = theme == "yozakura"
    css, rain = petals_rain(random.Random(7), ("#f7c3cf", "#fde4ea", "#f0a7b9", "#fff3f1"))
    extra_defs, sky, front = "", "", ""
    if night:
        extra_defs = (
            '<linearGradient id="dusk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f2a679"/>'
            '<stop offset=".55" stop-color="#c8607a"/><stop offset="1" stop-color="#6a1b26"/></linearGradient>'
            '<radialGradient id="moon"><stop offset="0" stop-color="#fff6ea"/><stop offset=".55" stop-color="#fbe3d6"/>'
            '<stop offset="1" stop-color="#fbe3d6" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="lamp" cx=".5" cy=".45"><stop offset="0" stop-color="#ffe7b0"/>'
            '<stop offset=".5" stop-color="#f08a5d"/><stop offset="1" stop-color="#b23a3a"/></radialGradient>'
            '<radialGradient id="halo"><stop offset="0" stop-color="#ffb27a" stop-opacity=".55"/>'
            '<stop offset="1" stop-color="#ffb27a" stop-opacity="0"/></radialGradient>'
            '<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3" result="b"/>'
            '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        )
        stars = "".join(
            f'<circle class="st" cx="{rnd.uniform(380, 1180):.0f}" cy="{rnd.uniform(10, 200):.0f}" '
            f'r="{rnd.uniform(.6, 1.6):.1f}" fill="#fff2e0" style="animation-delay:{rnd.uniform(2, 5):.1f}s,{rnd.uniform(0, 3):.1f}s"/>'
            for _ in range(34))
        sky = (f'{stars}<g class="moon"><circle cx="1010" cy="76" r="70" fill="url(#moon)" opacity=".5"/>'
               '<circle cx="1010" cy="76" r="30" fill="#fff4e6"/></g>')
        lamps = []
        for i, (x, ln) in enumerate(((470, 40), (560, 70), (650, 46), (740, 64))):
            lamps.append(
                f'<g class="lamp" style="animation-delay:{2.4+i*.35:.2f}s,{i*.6:.1f}s;transform-origin:{x}px 0px">'
                f'<line x1="{x}" y1="0" x2="{x}" y2="{ln}" stroke="#2a0a10" stroke-width="1.5"/>'
                f'<circle cx="{x}" cy="{ln+24}" r="46" fill="url(#halo)"/>'
                f'<rect x="{x-9}" y="{ln}" width="18" height="5" rx="1.5" fill="#2a0a10"/>'
                f'<ellipse cx="{x}" cy="{ln+24}" rx="17" ry="20" fill="url(#lamp)"/>'
                f'<path d="M{x-16} {ln+17}H{x+16}M{x-17} {ln+24}H{x+17}M{x-16} {ln+31}H{x+16}" stroke="rgba(120,30,30,.35)" stroke-width="1"/>'
                f'<rect x="{x-9}" y="{ln+43}" width="18" height="5" rx="1.5" fill="#2a0a10"/></g>')
        sky += "".join(lamps)
        front = f'<rect class="dusk" width="1200" height="{HERO_H}" fill="url(#dusk)"/>'
        css += (".dusk{animation:dusk 4.5s ease-in .4s both}@keyframes dusk{from{opacity:1}to{opacity:0}}"
                ".moon{animation:rise 3s ease-out 1.6s both}@keyframes rise{from{opacity:0;transform:translateY(40px)}to{opacity:1;transform:none}}"
                ".st{opacity:0;animation:fade 1.5s ease-out both,tw 3.5s ease-in-out infinite}"
                "@keyframes fade{to{opacity:.9}}@keyframes tw{50%{opacity:.35}}"
                ".lamp{animation:fade 1.6s ease-out both,sway 5s ease-in-out infinite}"
                "@keyframes sway{0%,100%{transform:rotate(-2.5deg)}50%{transform:rotate(2.5deg)}}")
    else:
        sky = ('<circle cx="1040" cy="70" r="120" fill="url(#sun)"/>')
        extra_defs = ('<radialGradient id="sun"><stop offset="0" stop-color="#fff1e4"/>'
                      '<stop offset="1" stop-color="#fbe3dc" stop-opacity="0"/></radialGradient>')
    css += "@media (prefers-reduced-motion:reduce){*{animation:none!important}.dusk{opacity:0}}"
    text_role = "#f0a7b9" if night else t["accent"]
    buttons = "".join(hero_button(t, night, *b) for b in BUTTONS)
    vx, vy, vw, vh = vb
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx} {vy} {vw} {vh}" width="{vw}" height="{vh}" role="img">
<title>Clara Alves — Engenharia de Software, IA e dados</title>
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["bg0"]}"/><stop offset="1" stop-color="{t["bg1"]}"/></linearGradient>
<linearGradient id="bark" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["bark0"]}"/><stop offset="1" stop-color="{t["bark1"]}"/></linearGradient>
<clipPath id="clip"><rect width="1200" height="{HERO_H}" rx="28"/></clipPath>
{flower_defs(t)}{extra_defs}
</defs>
<style>{css}</style>
<g clip-path="url(#clip)">
<rect width="1200" height="{HERO_H}" fill="url(#bg)"/>
{sky}
{branch_art(t, rnd, night)}
{rain}
<g font-family="{SANS}">
<text x="64" y="112" font-size="18" fill="{text_role}">Engenharia de Software &amp; Inteligência Artificial</text>
<text x="62" y="184" font-family="{SERIF}" font-size="66" letter-spacing="1.5" fill="{t["ink"]}">CLARA ALVES</text>
<text x="64" y="228" font-size="19" fill="{t["soft"]}">Machine Learning, NLP, IA generativa com RAG e arquitetura</text>
<text x="64" y="256" font-size="19" fill="{t["soft"]}">de soluções · residente em IA no Instituto Eldorado · UnB</text>
{buttons}
</g>
{front}
</g>
</svg>'''


# ---------- florada de contribuições ----------

LEVEL = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
QUERY = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
totalContributions weeks{contributionDays{date contributionCount contributionLevel}}}}}}"""


def fetch_calendar():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        return None
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": f"{USER}-readme"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if "errors" in data:
        raise SystemExit(f"Erro da API do GitHub: {data['errors']}")
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(d["date"], d["contributionCount"], LEVEL[d["contributionLevel"]])
              for d in w["contributionDays"]] for w in cal["weeks"]]
    return cal["totalContributions"], weeks


def sample_calendar():
    rnd = random.Random(2026)
    end = dt.date.today()
    start = end - dt.timedelta(days=end.weekday() + 1 + 52 * 7)
    weeks, total, day = [], 0, start
    while day <= end:
        week = []
        for _ in range(7):
            if day > end:
                break
            busy = .55 + .35 * math.sin(day.toordinal() / 23)
            n = 0 if rnd.random() > busy else rnd.choice((1, 1, 2, 3, 4, 6, 9))
            if day.weekday() >= 5 and rnd.random() < .6:
                n = 0
            lvl = 0 if n == 0 else 1 if n <= 1 else 2 if n <= 3 else 3 if n <= 5 else 4
            week.append((day.isoformat(), n, lvl))
            total += n
            day += dt.timedelta(days=1)
        weeks.append(week)
    return total, weeks


MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def florada(theme, total, weeks, sample):
    t = THEMES[theme]
    night = theme == "yozakura"
    cell, x0, y0 = 20, 70, 52
    width = x0 + len(weeks) * cell + 40
    height = y0 + 7 * cell + 64
    defs = []
    for lvl in range(1, 5):
        col = t["levels"][lvl]
        s = .3 + lvl * .07
        petals = "".join(f'<path d="{PETAL}" transform="rotate({a}) scale({s:.2f})"/>' for a in (0, 72, 144, 216, 288))
        center = "#f5c26b" if lvl < 4 or not night else "#c2405f"
        defs.append(f'<g id="l{lvl}" fill="{col}">{petals}<circle r="{1.4+lvl*.3:.1f}" fill="{center}"/></g>')
    cells, months, last_m = [], [], None
    for wi, week in enumerate(weeks):
        for date, count, lvl in week:
            d = dt.date.fromisoformat(date)
            di = (d.weekday() + 1) % 7  # domingo no topo, como no GitHub
            cx, cy = x0 + wi * cell + cell / 2, y0 + di * cell + cell / 2
            label = f"{count} contribuição" if count == 1 else f"{count} contribuições"
            if lvl == 0:
                cells.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="2.4" fill="{t["levels"][0]}"><title>{d:%d/%m/%Y}: {label}</title></circle>')
            else:
                cells.append(f'<g transform="translate({cx:.0f} {cy:.0f}) rotate({(wi*37+di*53) % 72})">'
                             f'<use class="b" href="#l{lvl}" style="animation-delay:{.3+wi*.035:.2f}s"/>'
                             f'<title>{d:%d/%m/%Y}: {label}</title></g>')
        first = dt.date.fromisoformat(week[0][0])
        if first.month != last_m and first.day <= 7:
            months.append(f'<text x="{x0 + wi*cell}" y="{y0-12}">{MONTHS[first.month-1]}</text>')
            last_m = first.month
    days = "".join(f'<text x="{x0-12}" y="{y0 + i*cell + 14}" text-anchor="end">{n}</text>'
                   for i, n in ((1, "seg"), (3, "qua"), (5, "sex")))
    legend_x = width - 40 - 5 * 24
    legend = [f'<text x="{legend_x - 10}" y="{height-26}" text-anchor="end">menos</text>']
    for lvl in range(5):
        lx = legend_x + lvl * 24 + 10
        legend.append(f'<circle cx="{lx}" cy="{height-31}" r="2.4" fill="{t["levels"][0]}"/>' if lvl == 0
                      else f'<use href="#l{lvl}" transform="translate({lx} {height-31})"/>')
    legend.append(f'<text x="{legend_x + 5*24 + 4}" y="{height-26}">mais</text>')
    note = "prévia com dados de exemplo" if sample else ""
    glow = ' filter="url(#glow)"' if night else ""
    lanterns = ""
    if False:  # sem espaço para as lanternas desde que o título saiu
        lanterns = "".join(
            f'<g class="lamp" style="transform-origin:{x}px 0px;animation-delay:{i*.8:.1f}s">'
            f'<line x1="{x}" y1="0" x2="{x}" y2="22" stroke="#1c0709" stroke-width="1.2"/>'
            f'<circle cx="{x}" cy="38" r="30" fill="url(#halo)"/>'
            f'<ellipse cx="{x}" cy="38" rx="11" ry="13" fill="url(#lamp)"/>'
            f'<rect x="{x-6}" y="22" width="12" height="4" rx="1" fill="#1c0709"/>'
            f'<rect x="{x-6}" y="50" width="12" height="4" rx="1" fill="#1c0709"/></g>'
            for i, x in enumerate((width - 150, width - 92)))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img">
<title>Florada de contribuições de {USER} no último ano: {total} contribuições</title>
<defs>{"".join(defs)}
<radialGradient id="lamp" cx=".5" cy=".45"><stop offset="0" stop-color="#ffe7b0"/><stop offset=".5" stop-color="#f08a5d"/><stop offset="1" stop-color="#b23a3a"/></radialGradient>
<radialGradient id="halo"><stop offset="0" stop-color="#ffb27a" stop-opacity=".45"/><stop offset="1" stop-color="#ffb27a" stop-opacity="0"/></radialGradient>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="1.6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
<style>
.b{{transform-box:fill-box;transform-origin:center;animation:bloom .7s cubic-bezier(.3,1.6,.5,1) both}}
@keyframes bloom{{from{{transform:scale(0) rotate(-60deg);opacity:0}}to{{transform:none;opacity:1}}}}
.lamp{{animation:sway 5s ease-in-out infinite}}@keyframes sway{{0%,100%{{transform:rotate(-3deg)}}50%{{transform:rotate(3deg)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
</style>
<rect width="{width}" height="{height}" rx="24" fill="url(#cg)" stroke="{t["line"]}"/>
{lanterns}
<g font-family="{SANS}">
<text x="{x0}" y="{height-26}" font-size="12" fill="{t["soft"]}">{note}</text>
<g font-size="12" fill="{t["soft"]}">{"".join(months)}{days}</g>
<g{glow}>{"".join(cells)}</g>
<g font-size="12" fill="{t["soft"]}">{"".join(legend)}</g>
</g>
</svg>'''


# ---------- habilidades ----------

SKILLS = [
    ("Linguagens", ["Python", "C++", "C", "JavaScript", "SQL"]),
    ("IA generativa", ["RAG", "Sistemas multiagente", "Bancos vetoriais (Qdrant)", "Busca híbrida", "Guardrails e prevenção de alucinações",
                       "API do Claude (Anthropic)", "Saídas estruturadas em JSON", "Proteção contra prompt injection"]),
    ("ML e NLP", ["scikit-learn", "PyTorch", "Hugging Face Transformers", "Fine-tuning de Transformers", "Ensembles",
                  "Calibração de probabilidades", "Explicabilidade de modelos"]),
    ("Ciência de dados", ["pandas", "NumPy", "Matplotlib", "EDA", "Limpeza e preparação de dados", "Prevenção de vazamento de dados",
                          "Avaliação de modelos (F1, ROC AUC, log loss)"]),
    ("Dados e MLOps", ["Pipelines de dados", "Fundamentos de ETL", "Web scraping", "MLflow", "Git LFS", "Data Warehouse e organização de dados"]),
    ("Métodos quantitativos", ["Decisão multicritério (AHP, CRITIC, entropia de Shannon)", "Análise de sensibilidade (Spearman)", "Busca em grade"]),
    ("Arquitetura", ["Arquitetura em camadas", "Desacoplamento de serviços", "Contratos de serviço",
                     "Diagramas de componentes, sequência e fluxo de dados", "ADRs"]),
    ("Segurança", ["LGPD", "Privacidade desde a concepção", "Modelagem de ameaças (STRIDE)", "OWASP Top 10 for LLM Applications"]),
    ("Web e APIs", ["FastAPI", "Flask", "APIs REST", "OpenAPI", "React", "Streamlit", "HTML/CSS", "Docker"]),
    ("Banco de dados", ["SQL", "MySQL", "PostgreSQL", "Prisma ORM", "Modelagem de dados"]),
    ("Algoritmos", ["Análise de complexidade", "Grafos", "Teoria dos números", "Ordenação e busca", "Otimização de soluções",
                    "Programação competitiva em C++"]),
    ("Engenharia", ["Scrum", "Requisitos e histórias de usuário", "Planejamento em MVPs", "Testes automatizados (pytest)",
                    "Automação com Playwright", "Documentação técnica", "Git e GitHub"]),
    ("Ferramentas", ["Excel e Google Sheets (intermediário)", "Tabelas dinâmicas", "PROCV", "Gráficos"]),
    ("Infra física", ["Noções de hardware (componentes e montagem)", "Fundamentos de eletrônica (circuitos e esquemas)"]),
]


def text_w(s, size=15):
    return sum(.56 if c not in "il.ItfjrJ() " else .3 for c in s) * size


PILL_TONES = {
    "hanami": ["#fbefec", "#f7e1e2", "#f1d3d7", "#ebc6cc", "#e4b8c0"],
    "yozakura": ["#4f1624", "#5d1c2c", "#6b2434", "#792c3d", "#873546"],
}


def skills(theme):
    t = THEMES[theme]
    tones = PILL_TONES[theme]
    x_lab, x0, right, row_h, gap = 48, 310, 1152, 52, 10
    avail = right - x0
    rows, y = [], 40
    for ci, (cat, items) in enumerate(SKILLS):
        ws = [text_w(it) + 40 for it in items]
        total = sum(ws) + gap * (len(ws) - 1)
        n = max(1, -(-int(total) // avail))
        # divide os itens em n linhas de largura parecida, sem passar da borda
        while True:
            target, lines, cur, cw = total / n, [], [], 0
            for it, w in zip(items, ws):
                if cur and (cw + gap + w > avail or (cw + w / 2 > target and len(lines) < n - 1)):
                    lines.append(cur); cur, cw = [], 0
                cw += (gap if cur else 0) + w; cur.append((it, w))
            lines.append(cur)
            if all(sum(w for _i, w in l) + gap * (len(l) - 1) <= avail for l in lines):
                break
            n += 1
        for li, l in enumerate(lines):
            nat = sum(w for _i, w in l) + gap * (len(l) - 1)
            extra = (avail - nat) / len(l)  # estica as pílulas até preencher a linha
            x, line = x0, []
            for it, w in l:
                line.append((it, x, w + extra)); x += w + extra + gap
            rows.append((cat if li == 0 else "", line, y, ci)); y += row_h
        y += 10
    height = y + 22
    body, k = [], 0
    for cat, line, ry, ci in rows:
        if cat:
            body.append(f'<rect x="{x_lab-2}" y="{ry+12}" width="12" height="12" rx="6" fill="{tones[ci % len(tones)]}" stroke="{t["line"]}"/>'
                        f'<text x="{x_lab+20}" y="{ry+27}" font-family="{SERIF}" font-size="21" fill="{t["ink"]}">{esc(cat)}</text>')
        for it, x, w in line:
            k += 1
            body.append(f'<g class="pop" style="animation-delay:{.2 + k*.06:.2f}s">'
                        f'<rect x="{x}" y="{ry}" width="{w:.0f}" height="40" rx="20" fill="{tones[ci % len(tones)]}" stroke="{t["line"]}"/>'
                        f'<text x="{x + w/2:.0f}" y="{ry+26}" text-anchor="middle" font-size="15" fill="{t["ink"]}">{esc(it)}</text></g>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {height}" width="1200" height="{height}" role="img">
<title>Habilidades: {esc("; ".join(c + ": " + ", ".join(i) for c, i in SKILLS))}</title>
<style>.pop{{transform-box:fill-box;transform-origin:center;animation:pop .6s cubic-bezier(.3,1.5,.5,1) both}}
@keyframes pop{{from{{opacity:0;transform:scale(.6)}}}}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>
<rect width="1200" height="{height}" rx="24" fill="url(#cg)" stroke="{t["line"]}"/>
<g font-family="{SANS}">{"".join(body)}</g>
</svg>'''


# ---------- cards de projeto ----------

PROJECTS = [
    dict(slug="caderninho", kicker="Projeto pessoal · dez 2026", title="Caderninho de Receitas", button="Site", wide=True,
         url="https://caderninho-de-receitas.vercel.app/",
         desc="Acervo digital com 169 sobremesas das fichas Receitas da Cláudia, com busca, filtros e PDF de cada receita. Um agente em Python padroniza os ingredientes e calcula o Índice Estimado de Facilidade de Compra (0 a 100), usado numa roleta de receitas.",
         high="169 receitas · índice de 0 a 100 · 89 testes com pytest", stack="HTML · CSS · JavaScript · Python · API do Claude · Playwright · Vercel"),
    dict(slug="sociodigital", kicker="Projeto · nov – dez 2026", title="Sócio Digital", button="Repositório",
         url="https://github.com/SocioDigital-Official/RES-IA-Challenge-2",
         desc="Copiloto fiscal com IA generativa para MEIs: responde com base na legislação via RAG, cita a norma e gera tarefas.",
         high="Arquitetura de soluções · LGPD · STRIDE e OWASP LLM", stack="FastAPI · PostgreSQL · Redis · Qdrant · Docker · React"),
    dict(slug="verificai", kicker="Projeto · set – out 2026", title="VerificAI", button="Repositório",
         url="https://github.com/alvezclari/verificAI",
         desc="Indicador de confiabilidade de notícias: recebe a URL e devolve pontuação de 0 a 100 com os trechos que pesaram.",
         high="F1 macro 0,88 · ROC AUC 0,96 · 42.591 registros", stack="mDeBERTa-v3 · PyTorch · scikit-learn · Flask · MLflow"),
    dict(slug="iogurt", kicker="Projeto na UnB · 2026", title="IOGURT", button="GitHub",
         url="https://github.com/iogurt-startup",
         desc="Plataforma web para clínicas veterinárias: pacientes e tutores, agenda, prontuários, vacinação e exames.",
         high="Requisitos · MVPs incrementais · modelagem do banco", stack="PostgreSQL · Prisma ORM · histórias de usuário"),
    dict(slug="licitanow", kicker="Dados públicos · UnB · 2024", title="LicitaNow", button="Repositório",
         url="https://github.com/unb-mds/2024-1-Squad-10",
         desc="Rankings e dashboards sobre contratos de dispensa de licitação no Distrito Federal, a partir da API do PNCP.",
         high="Transparência de gastos · dashboards interativos", stack="Python · Streamlit · API do PNCP · Git"),
]


def wrap(text, size, maxw):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if text_w(trial, size) > maxw and cur:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur]


def project_card(theme, pr):
    t = THEMES[theme]
    night = theme == "yozakura"
    W, H = (1200, 320) if pr.get("wide") else (600, 320)
    dmax = 1060 if pr.get("wide") else 430
    kick = "#f0a7b9" if night else "#b0465c"
    desc_c = "#ead8d5" if night else "#5a2a33"
    stack_c = "#c9a9ab" if night else "#8d5057"
    border = "#5a2430" if night else "#ecd8d4"
    bw = text_w(pr["button"] + " ↗", 16) + 40
    desc = "".join(f'<text x="34" y="{150 + i*27}" font-size="17" fill="{desc_c}">{esc(l)}</text>'
                   for i, l in enumerate(wrap(pr["desc"], 17, dmax)))
    pcol = ("#f7c3cf", "#fde4ea", "#f0a7b9") if night else ("#f0a7b9", "#e98aa3", "#f7c3cf")
    css, rain = petals_rain(random.Random(pr["slug"]), pcol, n=8 if pr.get("wide") else 5, w=W, h=320, x0=W // 5, size=(.8, 1.1), alpha=.5)
    css += (".u{animation:up .8s cubic-bezier(.2,.8,.2,1) both}@keyframes up{from{opacity:0;transform:translateY(12px)}}"
            ".btn{animation:up .8s cubic-bezier(.2,.8,.2,1) .1s both,pulse 3.4s ease-in-out 1.6s infinite}"
            "@keyframes pulse{50%{opacity:.8}}"
            ".hl{stroke-dasharray:420;stroke-dashoffset:420;animation:draw 1.2s ease-out 1s forwards}@keyframes draw{to{stroke-dashoffset:0}}"
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}.hl{stroke-dashoffset:0}}")
    g2 = "#4d1320" if night else "#fbeeec"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img">\n'
        f'<title>{esc(pr["title"])}: {esc(pr["desc"])}</title>\n'
        f'<defs>{flower_defs(t)}'
        f'<linearGradient id="bark" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["bark0"]}"/><stop offset="1" stop-color="{t["bark1"]}"/></linearGradient>'
        f'<linearGradient id="cg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["card"]}"/><stop offset="1" stop-color="{g2}"/></linearGradient>'
        f'<clipPath id="c"><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="22"/></clipPath>'
        f'<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2.2" result="b"/>'
        f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>\n'
        f'<style>{css}</style>\n'
        f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="22" fill="url(#cg)" stroke="{border}" stroke-width="1.5"/>\n'
        f'<g clip-path="url(#c)">{rain}</g>\n'
        f'<g font-family="{SANS}">'
        f'<text class="u" x="34" y="52" font-size="14" font-weight="600" fill="{kick}">{esc(pr["kicker"])}</text>'
        f'<rect class="btn" x="{W-34-bw:.0f}" y="28" width="{bw:.0f}" height="38" rx="19" fill="{kick}"/>'
        f'<text class="u" style="animation-delay:.1s" x="{W-34-bw/2:.0f}" y="53" text-anchor="middle" font-size="16" font-weight="600" fill="{"#3a0d14" if night else "#fffaf6"}">{esc(pr["button"])} ↗</text>'
        f'<text class="u" style="animation-delay:.15s" x="33" y="110" font-family="{SERIF}" font-size="40" fill="{t["ink"]}">{esc(pr["title"])}</text>'
        f'<g class="u" style="animation-delay:.3s">{desc}</g>'
        f'<text class="u" style="animation-delay:.45s" x="34" y="250" font-size="17" font-weight="700" fill="{kick}">{esc(pr["high"])}</text>'
        f'<line class="hl" x1="34" y1="264" x2="{34 + min(dmax - 10, text_w(pr["high"], 17)*1.05):.0f}" y2="264" stroke="{kick}" stroke-opacity=".45" stroke-width="1.5"/>'
        f'<text class="u" style="animation-delay:.6s" x="34" y="290" font-size="15" fill="{stack_c}">{esc(pr["stack"])}</text>'
        f'</g>\n</svg>')


# ---------- trajetória ----------

TIMELINE = [
    ("Agentes de IA e produto de dados", "Caderninho de Receitas · projeto pessoal",
     "Site acessível, agente em Python com revisão humana, API do Claude e índice com CRITIC e entropia.", "dez 2026"),
    ("Residente em IA", "Instituto de Pesquisas Eldorado · TIC em Trilhas para IA (MCTI)",
     "Machine Learning, NLP e IA generativa aplicados a problemas reais, em equipe.", "ago 2026 – atual"),
    ("Arquitetura de soluções", "Sócio Digital · copiloto fiscal com IA",
     "Camadas desacopladas, ADRs, LGPD e modelagem de ameaças (STRIDE, OWASP LLM).", "nov – dez 2026"),
    ("Ciência de dados e NLP", "VerificAI · confiabilidade de notícias",
     "EDA de 42.591 registros, fine-tuning do mDeBERTa-v3, ensemble calibrado e API em Flask.", "set – out 2026"),
    ("Requisitos e modelagem de dados", "IOGURT · Universidade de Brasília",
     "Requisitos, histórias de usuário, MVPs e modelagem do banco em PostgreSQL com Prisma.", "mar 2026 – jul 2026"),
    ("Pipeline de dados públicos", "LicitaNow · Universidade de Brasília",
     "Coleta, processamento e dashboards sobre contratos de dispensa de licitação do GDF.", "mar 2024 – set 2024"),
    ("Engenharia de Software", "Universidade de Brasília · bacharelado",
     "Graduação com previsão de conclusão em 2027.", "2022 – 2027"),
]


def timeline(theme):
    t = THEMES[theme]
    night = theme == "yozakura"
    acc = "#f0a7b9" if night else "#b0465c"
    desc_c = "#ead8d5" if night else "#5a2a33"
    date_c = "#c9a9ab" if night else "#8d5057"
    rail = "#6b2a36" if night else "#ecd3d1"
    border = "#5a2430" if night else "#ecd8d4"
    g2 = "#4d1320" if night else "#fbeeec"
    step, top = 112, 64
    H = top + step * (len(TIMELINE) - 1) + 108
    items = []
    for i, (role, org, desc, when) in enumerate(TIMELINE):
        y = top + i * step
        items.append(
            f'<g class="it" style="animation-delay:{.3 + i*.18:.2f}s">'
            f'<circle class="ring" cx="64" cy="{y}" r="15" fill="{acc}" fill-opacity=".22" style="animation-delay:{1.4 + i*.5:.1f}s"/>'
            f'<circle cx="64" cy="{y}" r="7" fill="{acc}"/>'
            f'<text x="112" y="{y+11}" font-family="{SERIF}" font-size="30" fill="{t["ink"]}">{esc(role)}</text>'
            f'<text x="1152" y="{y+8}" text-anchor="end" font-size="16" fill="{date_c}">{esc(when)}</text>'
            f'<text x="112" y="{y+42}" font-size="17" font-weight="600" fill="{acc}">{esc(org)}</text>'
            f'<text x="112" y="{y+70}" font-size="17" fill="{desc_c}">{esc(desc)}</text></g>')
    rl = step * (len(TIMELINE) - 1)
    title = "Trajetória: " + "; ".join(f"{r}, {o}, {w}" for r, o, _d, w in TIMELINE)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {H}" width="1200" height="{H}" role="img">\n'
        f'<title>{esc(title)}</title>\n'
        f'<defs><linearGradient id="cg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["card"]}"/>'
        f'<stop offset="1" stop-color="{g2}"/></linearGradient></defs>\n'
        f'<rect x="1" y="1" width="1198" height="{H-2}" rx="24" fill="url(#cg)" stroke="{border}" stroke-width="1.5"/>\n'
        f'<style>.it{{animation:up .7s cubic-bezier(.2,.8,.2,1) both}}@keyframes up{{from{{opacity:0;transform:translateX(-10px)}}}}'
        f'.ring{{transform-box:fill-box;transform-origin:center;animation:ping 3s ease-out infinite}}'
        f'@keyframes ping{{0%{{transform:scale(.7);opacity:.9}}70%,100%{{transform:scale(1.9);opacity:0}}}}'
        f'.rail{{stroke-dasharray:{rl};stroke-dashoffset:{rl};animation:draw 1.8s ease-out .2s forwards}}@keyframes draw{{to{{stroke-dashoffset:0}}}}'
        f'@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.rail{{stroke-dashoffset:0}}}}</style>\n'
        f'<line class="rail" x1="64" y1="{top}" x2="64" y2="{top + rl}" stroke="{rail}" stroke-width="3" stroke-linecap="round"/>\n'
        f'<g font-family="{SANS}">{"".join(items)}</g>\n</svg>')


# ---------- idiomas ----------

LANGS = [("Inglês", "Avançado", 3, "Professora de inglês em 2025–2026"),
         ("Espanhol", "Intermediário", 2, ""),
         ("Alemão", "Básico", 1, "")]


def languages(theme):
    t = THEMES[theme]
    night = theme == "yozakura"
    acc = "#f0a7b9" if night else "#b0465c"
    soft = "#c9a9ab" if night else "#8d5057"
    track = "#5a2430" if night else "#efdcda"
    border = "#5a2430" if night else "#ecd8d4"
    g2 = "#4d1320" if night else "#fbeeec"
    W, H, gap = 384, 150, 24
    cards = []
    for i, (name, level, n, note) in enumerate(LANGS):
        x = i * (W + gap) + 1
        segs = "".join(
            f'<rect class="seg" x="{x+32+k*112}" y="112" width="100" height="8" rx="4" '
            f'fill="{acc if k < n else track}" style="animation-delay:{.5+i*.15+k*.12:.2f}s"/>'
            for k in range(3))
        cards.append(
            f'<g class="u" style="animation-delay:{i*.15:.2f}s">'
            f'<rect x="{x}" y="1" width="{W-2}" height="{H-2}" rx="22" fill="url(#cg)" stroke="{border}" stroke-width="1.5"/>'
            f'<text x="{x+32}" y="62" font-family="{SERIF}" font-size="32" fill="{t["ink"]}">{esc(name)}</text>'
            f'<text x="{x+W-32}" y="60" text-anchor="end" font-size="16" font-weight="700" fill="{acc}">{esc(level)}</text>'
            f'<text x="{x+32}" y="94" font-size="15" fill="{soft}">{esc(note)}</text>{segs}</g>')
    total = 3 * W + 2 * gap
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {H}" width="{total}" height="{H}" role="img">\n'
        f'<title>Idiomas: ' + "; ".join(f"{a}, {b}" for a, b, _n, _d in LANGS) + '</title>\n'
        f'<defs><linearGradient id="cg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["card"]}"/>'
        f'<stop offset="1" stop-color="{g2}"/></linearGradient></defs>\n'
        '<style>.u{animation:up .8s cubic-bezier(.2,.8,.2,1) both}@keyframes up{from{opacity:0;transform:translateY(12px)}}'
        '.seg{transform-box:fill-box;transform-origin:left;animation:grow .6s ease-out both}@keyframes grow{from{transform:scaleX(0)}}'
        '@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>\n'
        f'<g font-family="{SANS}">{"".join(cards)}</g>\n</svg>')


# ---------- agora ----------

NOW = [
    ("Residência em Inteligência Artificial", "Instituto de Pesquisas Eldorado", "ago 2026 – atual",
     "Programa TIC em Trilhas para IA (MCTI): Machine Learning, NLP, IA generativa com RAG e arquitetura de soluções."),
    ("Caderninho de Receitas", "Projeto pessoal · acervo com agente de IA", "dez 2026",
     "Site com 169 sobremesas e um agente em Python que calcula o quanto cada receita é fácil de comprar."),
    ("Sócio Digital", "Projeto · copiloto fiscal com IA generativa", "nov – dez 2026",
     "Arquitetura multiagente com RAG e cálculo tributário determinístico, em equipe de cinco pessoas."),
]


def card_base(t, night, W, H):
    g2 = "#4d1320" if night else "#fbeeec"
    border = "#5a2430" if night else "#ecd8d4"
    return (f'<defs><linearGradient id="cg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["card"]}"/>'
            f'<stop offset="1" stop-color="{g2}"/></linearGradient>'
            f'<radialGradient id="glow" cx=".5" cy="0" r=".7"><stop offset="0" stop-color="{"#a4505f" if night else "#f3d3d6"}" stop-opacity=".7"/>'
            f'<stop offset="1" stop-color="{"#a4505f" if night else "#f3d3d6"}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="c"><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="24"/></clipPath></defs>'
            f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="24" fill="url(#cg)" stroke="{border}" stroke-width="1.5"/>')


def now_card(theme):
    t = THEMES[theme]
    night = theme == "yozakura"
    acc = "#f0a7b9" if night else "#b0465c"
    desc_c = "#ead8d5" if night else "#5a2a33"
    soft = "#c9a9ab" if night else "#8d5057"
    sep = "#5a2430" if night else "#ecd8d4"
    W, n, pad = 1200, len(NOW), 44
    colw = (W - 2 * pad) / n
    tw = colw - 40
    blocks, hmax = [], 0
    for i, (title, org, when, desc) in enumerate(NOW):
        x = pad + i * colw + (0 if i == 0 else 20)
        tl = wrap(title, 26, tw)
        y = 86
        parts = [f'<circle class="ping" cx="{x+6:.0f}" cy="46" r="6" fill="{acc}"/><circle cx="{x+6:.0f}" cy="46" r="6" fill="{acc}"/>'
                 f'<text x="{x+22:.0f}" y="51" font-size="14" font-weight="700" fill="{acc}">{esc(when)}</text>']
        for l in tl:
            parts.append(f'<text x="{x:.0f}" y="{y}" font-family="{SERIF}" font-size="26" fill="{t["ink"]}">{esc(l)}</text>'); y += 30
        y += 2
        for l in wrap(org, 15, tw):
            parts.append(f'<text x="{x:.0f}" y="{y}" font-size="15" font-weight="600" fill="{soft}">{esc(l)}</text>'); y += 21
        y += 8
        for l in wrap(desc, 15.5, tw):
            parts.append(f'<text x="{x:.0f}" y="{y}" font-size="15.5" fill="{desc_c}">{esc(l)}</text>'); y += 23
        hmax = max(hmax, y)
        blocks.append(f'<g class="u" style="animation-delay:{i*.18:.2f}s">{"".join(parts)}</g>')
    H = hmax + 18
    seps = "".join(f'<line x1="{pad + k*colw:.0f}" y1="36" x2="{pad + k*colw:.0f}" y2="{H-32}" stroke="{sep}" stroke-width="1.5"/>' for k in range(1, n))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img">\n'
        f'<title>Agora: ' + "; ".join(f"{a}, {b}" for a, b, _w, _l in NOW) + '</title>\n'
        '<style>.u{animation:up .8s cubic-bezier(.2,.8,.2,1) both}@keyframes up{from{opacity:0;transform:translateY(12px)}}'
        '.ping{transform-box:fill-box;transform-origin:center;animation:ping 2.4s ease-out infinite}'
        '@keyframes ping{0%{transform:scale(1);opacity:.7}80%,100%{transform:scale(3);opacity:0}}'
        '@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>\n'
        + card_base(t, night, W, H) + seps +
        f'<g font-family="{SANS}">{"".join(blocks)}</g>\n</svg>')


# ---------- vamos conversar ----------

CTA_H, CTA_SPLIT, CTA_GAP = 270, 172, 14


def cta_buttons():
    """Os mesmos botões do card do nome, na mesma ordem, centralizados."""
    total = sum(b[3] for b in BUTTONS) + CTA_GAP * (len(BUTTONS) - 1)
    x, out = 600 - total / 2, []
    for label, icon, _x, w in BUTTONS:
        out.append((label, icon, round(x), w))
        x += w + CTA_GAP
    return out


def cta(theme, vb=(0, 0, 1200, CTA_H)):
    t = THEMES[theme]
    night = theme == "yozakura"
    soft = "#d3bbb9" if night else "#8d5057"
    W, H = 1200, CTA_H
    vx, vy, vw, vh = vb
    css = (".u{animation:up .9s cubic-bezier(.2,.8,.2,1) both}@keyframes up{from{opacity:0;transform:translateY(14px)}}"
           "@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
    buttons = "".join(hero_button(t, night, label, icon, x, w, y=188) for label, icon, x, w in cta_buttons())
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx} {vy} {vw} {vh}" width="{vw}" height="{vh}" role="img">\n'
        f'<title>Vamos conversar? Engenharia de software, dados e IA.</title>\n<style>{css}</style>\n'
        f'<defs>{flower_defs(t)}</defs>'
        + card_base(t, night, W, H) +
        f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="24" fill="url(#glow)"/>'
        f'<text class="u" x="600" y="98" text-anchor="middle" font-family="{SERIF}" font-size="54" fill="{t["ink"]}">Vamos conversar?</text>'
        f'<text class="u" style="animation-delay:.2s" x="600" y="142" text-anchor="middle" font-family="{SANS}" font-size="19" fill="{soft}">'
        f'Para falar de engenharia de software, dados e inteligência artificial.</text>'
        f'<g class="u" style="animation-delay:.35s" font-family="{SANS}">{buttons}</g>\n</svg>')


def cta_pill(theme, label, primary):
    night = theme == "yozakura"
    w = text_w(label + " ↗", 17) + 60
    if primary:
        bg, fg, stroke = ("#f0a7b9", "#3a0d14", "#f0a7b9") if night else ("#6a1b26", "#f6f1ea", "#6a1b26")
    else:
        bg, fg, stroke = ("#3d0f19", "#f6f1ea", "#6b2a36") if night else ("#fffaf6", "#3a0d14", "#e6cfcb")
    text = label + (" ↗" if primary else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} 56" width="{w:.0f}" height="56" role="img">'
            f'<title>{esc(label)}</title>'
            f'<rect x="1" y="1" width="{w-2:.0f}" height="54" rx="27" fill="{bg}" stroke="{stroke}" stroke-width="1.5"/>'
            f'<text x="{w/2:.0f}" y="35" text-anchor="middle" font-family="{SANS}" font-size="17" font-weight="600" fill="{fg}">{esc(text)}</text></svg>')


def heading(theme, title):
    t = THEMES[theme]
    tw = text_w(title, 30) * 1.02
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 64" width="1200" height="64" role="img">
<title>{esc(title)}</title>
<defs>{flower_defs(t)}</defs>
<use href="#f" transform="translate(22 34) scale(.8)"/>
<text x="52" y="45" font-family="{SERIF}" font-size="32" fill="{t["ink"] if theme == "yozakura" else "#6a1b26"}">{esc(title)}</text>
<line x1="{70+tw:.0f}" y1="34" x2="1196" y2="34" stroke="{t["accent"]}" stroke-opacity=".45" stroke-dasharray="2 7" stroke-linecap="round"/>
</svg>'''


def pill(theme, label):
    t = THEMES[theme]
    w = text_w(label, 16) + 62
    bg = "#6a1b26" if theme == "hanami" else "#f6f1ea"
    fg = "#f6f1ea" if theme == "hanami" else "#3a0d14"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} 44" width="{w:.0f}" height="44" role="img">
<title>{esc(label)}</title><defs>{flower_defs(t)}</defs>
<rect width="{w:.0f}" height="44" rx="22" fill="{bg}"/>
<use href="#f" transform="translate(24 22) scale(.55)"/>
<text x="42" y="28" font-family="{SANS}" font-size="16" font-weight="600" fill="{fg}">{esc(label)}</text>
</svg>'''


HEADINGS = {"agora": "Agora", "projetos": "Projetos", "habilidades": "Habilidades",
            "trajetoria": "Trajetória", "idiomas": "Idiomas"}


# ---------- acabamento: degradê "pôr do sol" e fontes embutidas ----------
# Fundo dos cards no estilo "Pôr do sol" do Readme Card Studio (degradê diagonal + duas luzes
# suaves em cantos opostos), com as cores da paleta sakura.
SUNSET = {
    "hanami": dict(bg="#fbeee9", bg2="#fffaf7", p="#f0a7b9", q="#b0465c", op=.24),
    "yozakura": dict(bg="#3d1019", bg2="#1c070c", p="#f0a7b9", q="#d9577b", op=.22),
}
FONTS = Path(__file__).resolve().parent / "fonts"
FACES = [("Bricolage Grotesque", "BricolageGrotesque-700.ttf", "100 900"),
         ("Inter", "Inter-400.ttf", "100 449"), ("Inter", "Inter-500.ttf", "450 599"),
         ("Inter", "Inter-700.ttf", "600 900")]


def sunsetize(svg, theme):
    s = SUNSET[theme]
    defs = (f'<linearGradient id="cg" x1=".15" y1=".15" x2=".85" y2=".85"><stop stop-color="{s["bg"]}"/>'
            f'<stop offset="1" stop-color="{s["bg2"]}"/></linearGradient>'
            f'<radialGradient id="sp" cx="0" cy="0" r=".8"><stop stop-color="{s["p"]}"/><stop offset="1" stop-color="{s["p"]}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="sq" cx="1" cy="1" r=".8"><stop stop-color="{s["q"]}"/><stop offset="1" stop-color="{s["q"]}" stop-opacity="0"/></radialGradient>')
    svg = re.sub(r'<linearGradient id="cg".*?</linearGradient>', "", svg)
    if 'url(#cg)' not in svg:
        return svg
    svg = svg.replace("<defs>", "<defs>" + defs, 1) if "<defs>" in svg else re.sub(r"(<svg[^>]*>)", r"\1<defs>" + defs + "</defs>", svg, count=1)

    def layer(m):
        attrs = re.sub(r'\s(stroke|stroke-width)="[^"]*"', "", m.group(1) + m.group(2))
        stroke = re.search(r'\sstroke="([^"]*)"', m.group(0))
        edge = f'<rect{attrs} fill="none" stroke="{stroke.group(1)}" stroke-width="1.5"/>' if stroke else ""
        return (f'<rect{attrs} fill="url(#cg)"/><rect{attrs} fill="url(#sq)" opacity="{s["op"]}"/>'
                f'<rect{attrs} fill="url(#sp)" opacity="{s["op"]}"/>{edge}')
    return re.sub(r'<rect((?:\s[^>]*?)?)\sfill="url\(#cg\)"([^>]*?)/>', layer, svg)


def embed_fonts(svg):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    text = "".join(sorted(set(re.sub(r"<[^>]+>", " ", svg)))) + "0123456789 "
    rules = []
    for fam, fname, weight in FACES:
        if fam not in svg or (fname == "Inter-500.ttf" and 'font-weight="500"' not in svg):
            continue
        font = TTFont(FONTS / fname)
        sub = subset.Subsetter(subset.Options(layout_features=["kern", "liga"], hinting=False))
        sub.populate(text=text)
        sub.subset(font)
        font.flavor = "woff"
        buf = io.BytesIO()
        font.save(buf)
        data = base64.b64encode(buf.getvalue()).decode()
        rules.append(f"@font-face{{font-family:'{fam}';font-weight:{weight};src:url(data:font/woff;base64,{data}) format('woff')}}")
    return re.sub(r"(<svg[^>]*>)", r"\1<style>" + "".join(rules).replace("\\", "\\\\") + "</style>", svg, count=1)


def write(name, svg):
    OUT.mkdir(parents=True, exist_ok=True)
    theme = "yozakura" if "yozakura" in name else "hanami"
    svg = embed_fonts(sunsetize(svg, theme))
    (OUT / name).write_text(svg, encoding="utf-8")
    print("  ", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["florada"], help="gera só a florada de contribuições")
    args = ap.parse_args()

    cal = fetch_calendar()
    sample = cal is None
    if sample:
        print("Sem GITHUB_TOKEN: a florada sai como prévia com dados de exemplo.")
        cal = sample_calendar()
    total, weeks = cal
    for th in THEMES:
        write(f"florada-{th}.svg", florada(th, total, weeks, sample))
    if args.only:
        return
    for th in THEMES:
        write(f"habilidades-{th}.svg", skills(th))
        write(f"trajetoria-{th}.svg", timeline(th))
        write(f"idiomas-{th}.svg", languages(th))
        write(f"agora-{th}.svg", now_card(th))
        write(f"conversar-topo-{th}.svg", cta(th, (0, 0, 1200, CTA_SPLIT)))
        bts = cta_buttons()
        ccuts = [0] + [round(x + w + CTA_GAP / 2) for _l, _i, x, w in bts[:-1]] + [1200]
        cnames = [{"mail": "email", "in": "linkedin", "pdf": "curriculo", "web": "portfolio"}[b[1]] for b in bts]
        # o último botão fica numa fatia própria e o resto do card vira a fatia "fim"
        last_end = bts[-1][2] + bts[-1][3] + CTA_GAP // 2
        ccuts = ccuts[:-1] + [last_end, 1200]
        for n, a, b in zip(cnames + ["fim"], ccuts, ccuts[1:]):
            write(f"conversar-{n}-{th}.svg", cta(th, (a, CTA_SPLIT, b - a, CTA_H - CTA_SPLIT)))
        for pr in PROJECTS:
            write(f"projeto-{pr['slug']}-{th}.svg", project_card(th, pr))
        write(f"hero-topo-{th}.svg", hero(th, (0, 0, 1200, SPLIT)))
        cuts = [0] + [b[2] + b[3] + 7 for b in BUTTONS] + [1200]
        names = [b[1] if b[1] != "in" else "linkedin" for b in BUTTONS]
        names = [{"mail": "email", "linkedin": "linkedin", "pdf": "curriculo", "web": "portfolio"}[n] for n in names] + ["fim"]
        for n, a, b in zip(names, cuts, cuts[1:]):
            write(f"hero-{n}-{th}.svg", hero(th, (a, SPLIT, b - a, HERO_H - SPLIT)))
        for key, title in HEADINGS.items():
            write(f"titulo-{key}-{th}.svg", heading(th, title))


if __name__ == "__main__":
    main()
