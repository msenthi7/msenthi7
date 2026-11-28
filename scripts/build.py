#!/usr/bin/env python3
"""Render README.md and the SVG figures in assets/ from profile.toml.

    python scripts/build.py            # build in the repo this script lives in
    python scripts/build.py --root D   # build somewhere else (used by the tests)

Standard library only. Output is deterministic: the same profile.toml,
data/notebook.json and data/open_source.json always produce byte-identical
files, so the scheduled workflow only commits when something actually changed.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import tomllib
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import quote

MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', 'DejaVu Sans Mono', monospace"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"

# GitHub Primer colours, so the figures sit natively in either theme.
THEMES = {
    "dark": {
        "bg": "#0d1117", "panel": "#161b22", "border": "#30363d", "faint": "#21262d",
        "text": "#e6edf3", "muted": "#8b949e", "accent": "#d2a8ff", "accent2": "#79c0ff",
        "green": "#7ee787", "string": "#a5d6ff", "on_accent": "#0d1117", "raw_opacity": ".45",
    },
    "light": {
        "bg": "#ffffff", "panel": "#f6f8fa", "border": "#d0d7de", "faint": "#eaeef2",
        "text": "#1f2328", "muted": "#656d76", "accent": "#8250df", "accent2": "#0969da",
        "green": "#1a7f37", "string": "#0a3069", "on_accent": "#ffffff", "raw_opacity": ".3",
    },
}

REDUCED_MOTION = "@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }"


def svg_open(width: int, height: int, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">\n'
        f"<title>{escape(title)}</title>\n"
    )


def pct(t: float, total: float) -> str:
    return f"{max(0.0, min(100.0, 100 * t / total)):.2f}%"


# ── Hero: the profile introduces itself by decoding, token by token ─────────

@dataclass
class Token:
    text: str               # includes a leading space when one precedes it
    alternatives: list[str]  # runner-up candidates; empty for ordinary tokens

    @property
    def sampled(self) -> bool:
        return bool(self.alternatives)


def tokenize(answer: str) -> list[Token]:
    """Split the hero answer into word/punctuation tokens; {a|b|c} is sampled."""
    tokens = []
    for m in re.finditer(r"(\s*)(\{[^}]*\}|[\w'’\-]+|[^\w\s])", answer):
        lead, body = m.groups()
        space = " " if lead else ""
        if body.startswith("{"):
            chosen, *alternatives = body[1:-1].split("|")
            tokens.append(Token(space + chosen, alternatives))
        else:
            tokens.append(Token(space + body, []))
    return tokens


def candidate_probs(seed: str, n: int) -> list[float]:
    rng = random.Random(seed)
    probs = [rng.uniform(0.48, 0.79)]
    for _ in range(n - 1):
        probs.append((1 - sum(probs)) * rng.uniform(0.45, 0.7))
    return [round(p, 2) for p in probs]


def render_hero(profile: dict, theme: dict) -> str:
    handle = profile["identity"]["handle"]
    model_id = profile["identity"]["model_id"]
    hero = profile["hero"]
    tokens = tokenize(hero["answer"])

    W, PAD = 900, 32
    FS, CW = 19, 19 * 0.6              # monospace advance is ~0.6em
    max_chars = int((W - 2 * PAD) // CW)
    PFS, PCW = 15, 15 * 0.6
    SFS, SCW = 12, 12 * 0.6
    TOP, LH = 128, 34

    # Wrap tokens into lines and give each one a column.
    placed, line, col = [], 0, 0
    for tok in tokens:
        text = tok.text
        if col and col + len(text) > max_chars:
            line, col = line + 1, 0
        if col == 0:
            text = text.lstrip()
        placed.append((tok, text, line, col))
        col += len(text)
    n_lines = line + 1
    last_baseline = TOP + (n_lines - 1) * LH
    POP_ROW, POP_PAD = 19, 6
    H = last_baseline + 12 + 3 * POP_ROW + 2 * POP_PAD + 16

    # Timeline (seconds).
    prompt = f'generate("{hero["prompt"]}")'
    t = 0.35
    prompt_times = []
    for _ in ">>> " + prompt:
        prompt_times.append(t)
        t += 0.045
    think_from, think_to = t + 0.25, t + 1.25
    t = think_to + 0.05
    token_times = []
    for tok, *_ in placed:
        t += 0.75 if tok.sampled else 0.09
        token_times.append(t)
    done = t + 0.4
    T = done + 5.5
    fade_from, fade_to = T - 0.8, T - 0.3

    css, body, k = [], [], 0

    # Every element loops on the same period T with its own keyframes.
    def animate(frames: str) -> str:
        nonlocal k
        k += 1
        css.append(f"@keyframes k{k}{{{frames}}} .k{k}{{animation:k{k} {T:.2f}s linear infinite}}")
        return f"k{k}"

    def hold(a: float) -> str:
        """Appear at `a`, stay until the whole loop fades out."""
        return animate(f"0%,{pct(a, T)}{{opacity:0}} {pct(a + 0.06, T)},{pct(fade_from, T)}{{opacity:1}} "
                       f"{pct(fade_to, T)},100%{{opacity:0}}")

    def window(a: float, until: float) -> str:
        """Visible only between `a` and `until`."""
        return animate(f"0%,{pct(a, T)}{{opacity:0}} {pct(a + 0.08, T)},{pct(until, T)}{{opacity:1}} "
                       f"{pct(until + 0.12, T)},100%{{opacity:0}}")

    def flash(a: float) -> str:
        """A short highlight that fades within half a second."""
        return animate(f"0%,{pct(a, T)}{{opacity:0}} {pct(a + 0.05, T)}{{opacity:.45}} "
                       f"{pct(a + 0.55, T)},100%{{opacity:0}}")

    c = theme
    body.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="{c["bg"]}" stroke="{c["border"]}"/>')
    body.append(f'<path d="M0.5 40 V12.5 a12 12 0 0 1 12 -12 H{W - 12.5} a12 12 0 0 1 12 12 V40 Z" fill="{c["panel"]}"/>')
    body.append(f'<line x1="0.5" y1="40.5" x2="{W - 0.5}" y2="40.5" stroke="{c["border"]}"/>')
    for i, dot in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        body.append(f'<circle cx="{22 + 18 * i}" cy="20.5" r="6" fill="{dot}"/>')
    body.append(f'<text x="{W / 2}" y="25" text-anchor="middle" font-family="{MONO}" font-size="12" '
                f'fill="{c["muted"]}">{escape(handle)} — inference</text>')
    body.append(f'<text x="{W - 18}" y="25" text-anchor="end" font-family="{MONO}" font-size="12" '
                f'fill="{c["muted"]}">{escape(model_id)} · T=0.7</text>')

    # Prompt, typed one character at a time.
    colours = [c["green"]] * 4 + [c["text"]] * len("generate(")
    colours += [c["string"]] * (len(hero["prompt"]) + 2) + [c["text"]]
    for i, (ch, a, fill) in enumerate(zip(">>> " + prompt, prompt_times, colours)):
        if ch == " ":
            continue
        body.append(f'<text class="{hold(a)}" x="{PAD + i * PCW:.1f}" y="78" font-family="{MONO}" '
                    f'font-size="{PFS}" fill="{fill}" textLength="{PCW:.1f}" '
                    f'lengthAdjust="spacingAndGlyphs">{escape(ch)}</text>')

    body.append(f'<text class="{window(think_from, think_to)}" style="opacity:0" x="{PAD}" y="{TOP}" '
                f'font-family="{MONO}" font-size="15" font-style="italic" fill="{c["muted"]}">'
                f'∴ thinking…</text>')

    # Answer tokens: a brief highlight marks each token boundary as it streams.
    popovers = []
    for (tok, text, ln, col), a in zip(placed, token_times):
        lead = len(text) - len(text.lstrip())
        x = PAD + (col + lead) * CW
        y = TOP + ln * LH
        word = text.strip()
        width = len(word) * CW
        body.append(f'<rect class="{flash(a)}" style="opacity:0" x="{x - 2:.1f}" y="{y - FS + 2}" '
                    f'width="{width + 4:.1f}" height="{FS + 6}" rx="4" fill="{c["accent2"]}"/>')
        fill = c["accent"] if tok.sampled else c["text"]
        weight = ' font-weight="600"' if tok.sampled else ""
        body.append(f'<text class="{hold(a)}" x="{x:.1f}" y="{y}" font-family="{MONO}" font-size="{FS}" '
                    f'fill="{fill}"{weight} textLength="{width:.1f}" lengthAdjust="spacingAndGlyphs">'
                    f"{escape(word)}</text>")
        if tok.sampled:
            popovers.append((tok, word, x, y, a))

    # Top-k popovers: the candidates the "model" chose between at each sampled token.
    for tok, word, x, y, a in popovers:
        options = [word] + tok.alternatives
        probs = candidate_probs(f"{handle}:{word}", len(options))
        name_w = max(len(o) for o in options) * SCW
        box_w = 10 + 14 + name_w + 10 + 64 + 8 + 4 * SCW + 10
        box_h = len(options) * POP_ROW + 2 * POP_PAD
        bx = min(max(x - 6, PAD - 6), W - PAD - box_w)
        by = y + 12
        rows = [f'<rect x="{bx:.1f}" y="{by}" width="{box_w:.1f}" height="{box_h}" rx="7" '
                f'fill="{c["panel"]}" stroke="{c["border"]}"/>']
        for i, (opt, p) in enumerate(zip(options, probs)):
            ry = by + POP_PAD + i * POP_ROW + 14
            chosen = i == 0
            colour = c["accent"] if chosen else c["muted"]
            if chosen:
                rows.append(f'<text x="{bx + 10:.1f}" y="{ry}" font-family="{MONO}" font-size="{SFS}" '
                            f'fill="{colour}">▸</text>')
            rows.append(f'<text x="{bx + 24:.1f}" y="{ry}" font-family="{MONO}" font-size="{SFS}" '
                        f'fill="{colour}">{escape(opt)}</text>')
            bar_x = bx + 24 + name_w + 10
            rows.append(f'<rect x="{bar_x:.1f}" y="{ry - 9}" width="64" height="8" rx="2" fill="{c["faint"]}"/>')
            rows.append(f'<rect x="{bar_x:.1f}" y="{ry - 9}" width="{64 * p:.1f}" height="8" rx="2" '
                        f'fill="{colour}"/>')
            rows.append(f'<text x="{bar_x + 72:.1f}" y="{ry}" font-family="{MONO}" font-size="{SFS}" '
                        f'fill="{colour}">{p:.2f}</text>')
        body.append(f'<g class="{window(a - 0.7, a + 0.35)}" style="opacity:0">' + "".join(rows) + "</g>")

    # Cursor and run statistics once decoding finishes.
    _, last_text, last_ln, last_col = placed[-1]
    cx = PAD + (last_col + len(last_text)) * CW + 3
    cy = TOP + last_ln * LH
    css.append("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}} .blink{animation:blink 1s steps(1) infinite}")
    body.append(f'<g class="{hold(done)}" style="opacity:0"><rect class="blink" x="{cx:.1f}" y="{cy - FS + 3}" '
                f'width="{CW * 0.6:.1f}" height="{FS}" fill="{c["accent"]}"/></g>')
    stats = (f'<tspan fill="{c["muted"]}">▸ {len(tokens)} tokens · temperature 0.7 · </tspan>'
             f'<tspan fill="{c["green"]}">done ✓</tspan>')
    body.append(f'<text class="{hold(done + 0.15)}" style="opacity:0" x="{PAD}" y="{last_baseline + 46}" '
                f'font-family="{MONO}" font-size="12.5">{stats}</text>')

    return (svg_open(W, H, f"{profile['identity']['name']}: {re.sub(r'[{}]|[|][^}]*', '', hero['answer'])}")
            + "<style>" + "\n".join(css) + "\n" + REDUCED_MOTION + "</style>\n"
            + "\n".join(body) + "\n</svg>\n")


# ── Attention map: domains attend over methods, computed from project tags ──

def attention_matrix(profile: dict) -> tuple[list[str], list[tuple[str, str]], list[list[float]], list[int]]:
    cfg = profile["attention"]
    domains, keys, tau = cfg["domains"], cfg["keys"], cfg.get("temperature", 1.0)
    key_ids = [kid for kid, _ in keys]
    counts = {d: {kid: 0 for kid in key_ids} for d in domains}
    runs = {d: 0 for d in domains}
    for p in profile["projects"]:
        if p["domain"] not in counts:
            raise SystemExit(f"project {p['name']!r}: unknown domain {p['domain']!r}")
        runs[p["domain"]] += 1
        for u in p.get("uses", []):
            if u not in counts[p["domain"]]:
                raise SystemExit(f"project {p['name']!r}: unknown method {u!r} (see [attention].keys)")
            counts[p["domain"]][u] += 1
    matrix = []
    for d in domains:
        exps = [math.exp(counts[d][kid] / tau) for kid in key_ids]
        total = sum(exps)
        matrix.append([e / total for e in exps])
    return domains, keys, matrix, [runs[d] for d in domains]


def render_attention(profile: dict, theme: dict) -> str:
    domains, keys, matrix, runs = attention_matrix(profile)
    c = theme
    W = 900
    GX, PITCH_X, CELL_W = 196, 72, 68
    GY, PITCH_Y, CELL_H = 132, 48, 44
    H = GY + len(domains) * PITCH_Y + 52
    peak = max(max(row) for row in matrix)
    tau = profile["attention"].get("temperature", 1.0)

    css = [
        "@keyframes in{from{opacity:0}to{opacity:1}}",
        ".cell{animation:in .5s ease-out both}",
        "@keyframes scan{" + " ".join(
            f"{100 * i / len(domains):.2f}%{{transform:translateY({i * PITCH_Y}px)}}" for i in range(len(domains))
        ) + "}",
        f".scan{{animation:scan {2.2 * len(domains):.1f}s steps(1,end) 1.4s infinite}}",
        REDUCED_MOTION,
    ]
    body = [
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="{c["bg"]}" stroke="{c["border"]}"/>',
        f'<text x="28" y="34" font-family="{SANS}" font-size="15" font-weight="600" fill="{c["text"]}">'
        "What I use, by area</text>",
        f'<text x="{W - 28}" y="34" text-anchor="end" font-family="{SANS}" font-size="12" fill="{c["muted"]}">'
        "darker = used more · each row adds up to 100%</text>",
    ]
    for j, (_, label) in enumerate(keys):
        cx = GX + j * PITCH_X + CELL_W / 2
        body.append(f'<text x="{cx:.1f}" y="{GY - 12}" transform="rotate(-32 {cx:.1f} {GY - 12})" '
                    f'font-family="{SANS}" font-size="12" fill="{c["muted"]}">{escape(label)}</text>')

    scan_w = GX + len(keys) * PITCH_X - 20
    body.append(f'<g class="scan"><rect x="20" y="{GY - 3}" width="{scan_w}" height="{CELL_H + 6}" rx="8" '
                f'fill="none" stroke="{c["accent2"]}" stroke-width="1.5" stroke-dasharray="4 3"/></g>')

    for i, (domain, row, n) in enumerate(zip(domains, matrix, runs)):
        y = GY + i * PITCH_Y
        cy = y + CELL_H / 2
        body.append(f'<text x="{GX - 16}" y="{cy - 1:.1f}" text-anchor="end" font-family="{SANS}" '
                    f'font-size="14" font-weight="600" fill="{c["text"]}">{escape(domain)}</text>')
        body.append(f'<text x="{GX - 16}" y="{cy + 15:.1f}" text-anchor="end" font-family="{MONO}" '
                    f'font-size="11" fill="{c["muted"]}">{n} project{"s" if n != 1 else ""}</text>')
        best = max(row)
        for j, w in enumerate(row):
            x = GX + j * PITCH_X
            level = (w / peak) ** 0.75
            label = f"{round(100 * w)}%"
            ink = c["on_accent"] if level > 0.55 else c["muted"]
            weight = ' font-weight="700"' if math.isclose(w, best) else ""
            body.append(
                f'<g class="cell" style="animation-delay:{0.05 * (i + j):.2f}s">'
                f'<rect x="{x}" y="{y}" width="{CELL_W}" height="{CELL_H}" rx="6" fill="{c["faint"]}"/>'
                f'<rect x="{x}" y="{y}" width="{CELL_W}" height="{CELL_H}" rx="6" fill="{c["accent"]}" '
                f'fill-opacity="{0.04 + 0.96 * level:.3f}"/>'
                f'<text x="{x + CELL_W / 2}" y="{cy + 4:.1f}" text-anchor="middle" font-family="{MONO}" '
                f'font-size="12"{weight} fill="{ink}">{label}</text></g>'
            )

    fy = GY + len(domains) * PITCH_Y + 22
    body.append(f'<text x="28" y="{fy}" font-family="{SANS}" font-size="12" fill="{c["muted"]}">'
                "Counted from the tools listed on each of my projects. Bold = what I use most in that area.</text>")
    gx0 = W - 28 - 180
    body.append(f'<text x="{gx0 - 8}" y="{fy}" text-anchor="end" font-family="{MONO}" font-size="11" '
                f'fill="{c["muted"]}">0%</text>')
    for s in range(10):
        body.append(f'<rect x="{gx0 + 14 * s}" y="{fy - 10}" width="14" height="12" fill="{c["accent"]}" '
                    f'fill-opacity="{0.04 + 0.96 * (s / 9):.2f}"/>')
    body.append(f'<text x="{gx0 + 148}" y="{fy}" font-family="{MONO}" font-size="11" fill="{c["muted"]}">'
                f"{round(100 * peak)}%</text>")

    return (svg_open(W, H, "What I use, by area: how often each kind of tool appears in my projects")
            + "<style>" + "\n".join(css) + "</style>\n" + "\n".join(body) + "\n</svg>\n")


# ── Training run: a career plotted as a loss curve with checkpoints ─────────

def loss_curve(profile: dict, t0: float, t1: float, n: int = 420) -> tuple[list[float], list[float], list[float]]:
    rng = random.Random(f"{profile['identity']['handle']}:loss")
    spikes = [(cp["when"], cp["spike"]) for cp in profile["checkpoints"] if cp.get("spike")]
    ts, raw = [], []
    for i in range(n):
        t = t0 + (t1 - t0) * i / (n - 1)
        value = 0.22 + 1.25 * (1 + 2.2 * (t - t0)) ** -0.75
        for when, amp in spikes:
            start = when - 0.05
            if t >= start:
                value += amp * min(1.0, (t - start) / 0.05) * math.exp(-max(0.0, t - when) / 0.28)
        noise = rng.gauss(0, 0.07) + (rng.random() < 0.04) * rng.uniform(0.05, 0.18)
        ts.append(t)
        raw.append(max(0.05, value * (1 + noise)))
    smooth, ema = [], raw[0]
    for v in raw:
        ema = 0.9 * ema + 0.1 * v
        smooth.append(ema)
    return ts, raw, smooth


def render_training(profile: dict, theme: dict) -> str:
    c = theme
    cps = profile["checkpoints"]
    W = 900
    X0, X1, Y0, Y1 = 64, 868, 64, 250
    T0, T_END = cps[0]["when"] - 0.25, cps[-1]["when"]
    AX0, AX1 = T0, T_END + 0.25
    YMAX = 1.8
    ts, raw, smooth = loss_curve(profile, T0, T_END)

    def sx(t: float) -> float:
        return X0 + (X1 - X0) * (t - AX0) / (AX1 - AX0)

    def sy(v: float) -> float:
        return Y1 - (Y1 - Y0) * min(v, YMAX) / YMAX

    def path(values: list[float]) -> str:
        return "M" + " L".join(f"{sx(t):.1f} {sy(v):.1f}" for t, v in zip(ts, values))

    legend_rows = math.ceil(len(cps) / 2)
    LY = Y1 + 50
    H = LY + legend_rows * 24 + 14
    draw = 3.2

    css = [
        "@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}",
        f".curve{{stroke-dasharray:1;stroke-dashoffset:1;animation:draw {draw}s ease-in-out .2s forwards}}",
        "@keyframes in{from{opacity:0}to{opacity:1}}",
        ".pop{animation:in .4s ease-out both}",
        "@keyframes pulse{from{transform:scale(1);opacity:.7}to{transform:scale(2.2);opacity:0}}",
        ".pulse{transform-box:fill-box;transform-origin:center;animation:pulse 1.8s ease-out infinite}",
        "@media (prefers-reduced-motion: reduce) { * { animation: none !important; } "
        ".curve { stroke-dashoffset: 0 !important; } }",
    ]
    body = [
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="{c["bg"]}" stroke="{c["border"]}"/>',
        f'<text x="28" y="34" font-family="{MONO}" font-size="14" fill="{c["text"]}">train/loss'
        f'<tspan fill="{c["muted"]}" font-family="{SANS}" font-size="13">  — what I don\'t know yet</tspan></text>',
        f'<line x1="{W - 220}" y1="30" x2="{W - 200}" y2="30" stroke="{c["accent"]}" stroke-width="2.5"/>',
        f'<text x="{W - 194}" y="34" font-family="{SANS}" font-size="12" fill="{c["muted"]}">trend</text>',
        f'<line x1="{W - 130}" y1="30" x2="{W - 110}" y2="30" stroke="{c["muted"]}" stroke-width="1" opacity=".6"/>',
        f'<text x="{W - 104}" y="34" font-family="{SANS}" font-size="12" fill="{c["muted"]}">week to week</text>',
    ]
    for v in (0.5, 1.0, 1.5):
        body.append(f'<line x1="{X0}" y1="{sy(v):.1f}" x2="{X1}" y2="{sy(v):.1f}" stroke="{c["faint"]}"/>')
        body.append(f'<text x="{X0 - 10}" y="{sy(v) + 4:.1f}" text-anchor="end" font-family="{MONO}" '
                    f'font-size="11" fill="{c["muted"]}">{v:.1f}</text>')
    body.append(f'<line x1="{X0}" y1="{Y1}" x2="{X1}" y2="{Y1}" stroke="{c["border"]}"/>')
    for year in range(math.ceil(AX0), math.floor(AX1) + 1):
        body.append(f'<line x1="{sx(year):.1f}" y1="{Y1}" x2="{sx(year):.1f}" y2="{Y1 + 5}" stroke="{c["border"]}"/>')
        body.append(f'<text x="{sx(year):.1f}" y="{Y1 + 19}" text-anchor="middle" font-family="{MONO}" '
                    f'font-size="11" fill="{c["muted"]}">{year}</text>')

    body.append(f'<path class="pop" style="animation-delay:.3s" d="{path(raw)}" fill="none" '
                f'stroke="{c["muted"]}" stroke-width="1" opacity="{c["raw_opacity"]}"/>')
    body.append(f'<path class="curve" pathLength="1" d="{path(smooth)}" fill="none" stroke="{c["accent"]}" '
                f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')

    def on_curve(when: float) -> tuple[float, float]:
        i = min(range(len(ts)), key=lambda j: abs(ts[j] - when))
        return sx(ts[i]), sy(smooth[i])

    prev_x = -math.inf
    for n, cp in enumerate(cps, 1):
        x, y = on_curve(cp["when"])
        delay = 0.2 + draw * (x - X0) / (X1 - X0)
        last = n == len(cps)
        parts = []
        if x - prev_x < 22:  # too close to the previous marker: lift it on a stem
            parts.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x:.1f}" y2="{y - 17:.1f}" stroke="{c["accent2"]}"/>')
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" fill="{c["accent2"]}"/>')
            y -= 26
        prev_x = x
        if last:
            parts.append(f'<circle class="pulse" cx="{x:.1f}" cy="{y:.1f}" r="8" fill="none" '
                         f'stroke="{c["green"]}" stroke-width="2"/>')
        ring = c["green"] if last else c["accent2"]
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" fill="{c["bg"]}" stroke="{ring}" stroke-width="1.8"/>')
        parts.append(f'<text x="{x:.1f}" y="{y + 3.5:.1f}" text-anchor="middle" font-family="{MONO}" '
                     f'font-size="10" font-weight="700" fill="{ring}">{n}</text>')
        if cp.get("note"):  # above the flat stretch before the shift, with a leader to the marker
            parts.append(f'<line x1="{x - 12:.1f}" y1="{y - 34:.1f}" x2="{x - 6:.1f}" y2="{y - 10:.1f}" '
                         f'stroke="{c["muted"]}"/>')
            parts.append(f'<text x="{x - 16:.1f}" y="{y - 38:.1f}" text-anchor="end" font-family="{SANS}" '
                         f'font-size="11.5" font-style="italic" fill="{c["muted"]}">{escape(cp["note"])}</text>')
        if last:
            parts.append(f'<text x="{x - 14:.1f}" y="{y + 32:.1f}" text-anchor="end" font-family="{SANS}" '
                         f'font-size="11.5" font-style="italic" fill="{c["green"]}">still training · no early stopping</text>')
        body.append(f'<g class="pop" style="animation-delay:{delay:.2f}s">' + "".join(parts) + "</g>")

    for n, cp in enumerate(cps, 1):
        col, row = divmod(n - 1, legend_rows)
        lx = 34 + col * 430
        ly = LY + row * 24
        ring = c["green"] if n == len(cps) else c["accent2"]
        body.append(f'<circle cx="{lx + 8}" cy="{ly - 4}" r="8" fill="none" stroke="{ring}" stroke-width="1.5"/>')
        body.append(f'<text x="{lx + 8}" y="{ly - 0.5}" text-anchor="middle" font-family="{MONO}" font-size="9.5" '
                    f'font-weight="700" fill="{ring}">{n}</text>')
        body.append(f'<text x="{lx + 24}" y="{ly}" font-family="{MONO}" font-size="11" fill="{c["muted"]}">'
                    f'{escape(cp.get("date") or "")}</text>')
        body.append(f'<text x="{lx + 92}" y="{ly}" font-family="{SANS}" font-size="12.5" fill="{c["text"]}">'
                    f'{escape(cp["label"])}</text>')

    return (svg_open(W, H, "Training run: my path from electronics to machine learning, drawn as a loss curve")
            + "<style>" + "\n".join(css) + "</style>\n" + "\n".join(body) + "\n</svg>\n")


# ── README ──────────────────────────────────────────────────────────────────

def picture(name: str, alt: str) -> str:
    return (
        "<picture>\n"
        f'  <source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">\n'
        f'  <img alt="{escape(alt)}" src="assets/{name}-light.svg" width="100%">\n'
        "</picture>"
    )


def badge(label: str, message: str, colour: str, href: str, logo: str = "") -> str:
    def enc(s: str) -> str:
        return s.replace("-", "--").replace("_", "__").replace(" ", "%20")
    logo_q = f"&logo={logo}&logoColor=white" if logo else ""
    src = f"https://img.shields.io/badge/{enc(label)}-{enc(message)}-{colour}?style=flat-square{logo_q}"
    return f'<a href="{href}"><img alt="{escape(label)}: {escape(message)}" src="{src}"></a>'


def render_stack(profile: dict) -> str:
    """Tech-stack badges, one table row per group (shields.io for-the-badge)."""
    def enc(s: str) -> str:
        return quote(s.replace("-", "--").replace("_", "__"), safe="")

    def light(hex_: str) -> bool:
        r, g, b = (int(hex_[i:i + 2], 16) for i in (0, 2, 4))
        return 0.299 * r + 0.587 * g + 0.114 * b > 160

    rows = ["| Area | Tools |", "|:--|:--|"]
    for group in profile.get("stack", []):
        badges = []
        for name, logo, colour in group["items"]:
            fg = "000000" if light(colour) else "ffffff"
            logo_q = f"&logo={logo}&logoColor={fg}" if logo else ""
            src = f"https://img.shields.io/badge/{enc(name)}-{colour}?style=for-the-badge{logo_q}"
            badges.append(f'<img alt="{escape(name)}" src="{src}">')
        rows.append(f"| **{group['group']}** | {' '.join(badges)} |")
    return "\n".join(rows)


def repo_url(handle: str, repo: str) -> str:
    return f"https://github.com/{repo}" if "/" in repo else f"https://github.com/{handle}/{repo}"


def run_ids(projects: list[dict]) -> dict[str, str]:
    ordered = sorted(projects, key=lambda p: (p["date"], p["name"]))
    return {p["name"]: f"exp-{i:02d}" for i, p in enumerate(ordered, 1)}


def render_cards(profile: dict) -> str:
    handle = profile["identity"]["handle"]
    featured = [p for p in profile["projects"] if p.get("featured")]  # cards keep profile.toml order
    cells = []
    for p in featured:
        stack = f'<sub><b>Built with</b> {escape(p["stack"])}</sub>\n' if p.get("stack") else ""
        cells.append(
            '<td width="50%" valign="top">\n'
            f'<b><a href="{repo_url(handle, p["repo"])}">{escape(p["name"])}</a></b> <sub>· {escape(p["domain"])}</sub><br>\n'
            f'<i>{escape(p["question"])}</i><br>\n'
            f'<sub><b>How</b> {escape(p["method"])}</sub><br>\n'
            f'<sub><b>Result</b> {escape(p["result"])}</sub><br>\n'
            f"{stack}"
            "</td>"
        )
    rows = ["<tr>\n" + "\n".join(cells[i:i + 2]) + "\n</tr>" for i in range(0, len(cells), 2)]
    others = sorted((p for p in profile["projects"] if not p.get("featured")), key=lambda p: p["date"], reverse=True)
    more = "\n".join(f'- [{p["name"]}]({repo_url(handle, p["repo"])}): {p["summary"]}' for p in others)
    return (
        "<table>\n" + "\n".join(rows) + "\n</table>\n\n"
        f"<details>\n<summary><b>{len(others)} more projects</b></summary>\n\n{more}\n\n</details>"
    )


# ── Open source: pull requests to other people's projects ───────────────────

# Shown statuses, in display order. A closed, unmerged PR is left out.
OSS_STATUS = {
    "merged": ("merged", "8250df"),
    "open": ("in review", "1a7f37"),
    "draft": ("draft", "6e7781"),
}


def open_source(profile: dict, fetched: list[dict] | None = None) -> list[dict]:
    """Merge the status GitHub reported (data/open_source.json) with the notes in profile.toml.

    GitHub wins on status; profile.toml can set a cleaner title, adds the summary
    and the issue fixed, and is the whole list when nothing has been fetched yet.
    """
    handle = profile["identity"]["handle"].lower()
    cfg = profile.get("open_source", {})
    skip = {r.lower() for r in cfg.get("skip_repos", [])}
    notes = cfg.get("prs", [])
    for n in notes:
        if n.get("status", "open") not in OSS_STATUS:
            raise SystemExit(f"open_source {n['repo']}#{n['number']}: unknown status {n['status']!r}")
    by_key = {(n["repo"].lower(), n["number"]): n for n in notes}
    rows = {(r["repo"].lower(), r["number"]): dict(r) for r in fetched or []}
    for key, n in by_key.items():
        rows.setdefault(key, {"repo": n["repo"], "number": n["number"], "title": n["title"],
                              "url": f"https://github.com/{n['repo']}/pull/{n['number']}",
                              "status": n.get("status", "open"), "opened": n.get("opened", ""), "merged": ""})
    out = []
    for key, r in rows.items():
        if r["status"] not in OSS_STATUS or key[0] in skip or key[0].split("/")[0] == handle:
            continue
        n = by_key.get(key, {})
        issue = n.get("issue")
        out.append({
            **r,
            "title": n.get("title") or r["title"],
            "label": OSS_STATUS[r["status"]][0],
            "repo_url": f"https://github.com/{r['repo']}",
            "summary": n.get("summary", ""),
            "issue": issue or 0,
            "issue_url": f"https://github.com/{r['repo']}/issues/{issue}" if issue else "",
        })
    order = list(OSS_STATUS)
    out.sort(key=lambda r: (r["repo"].lower(), r["number"]))
    out.sort(key=lambda r: r["merged"] or r["opened"], reverse=True)
    out.sort(key=lambda r: order.index(r["status"]))
    return out


def md_cell(s: str) -> str:
    """Text from GitHub or profile.toml → safe inside a Markdown table cell."""
    s = escape(" ".join(s.split()), quote=False)
    return re.sub(r"([\\`*_\[\]|])", r"\\\1", s)


def render_open_source(entries: list[dict]) -> str:
    if not entries:
        return "_Nothing here yet: my first contributions are on the way._"
    counts = [(label, sum(e["status"] == key for e in entries)) for key, (label, _) in OSS_STATUS.items()]
    tally = ", ".join(f"{n} {label}" for label, n in counts if n)
    rows = ["| Project | Pull request | Status |", "|:--|:--|:--|"]
    for e in entries:
        label, colour = OSS_STATUS[e["status"]]
        status = (f'<img alt="{escape(label)}" '
                  f'src="https://img.shields.io/badge/{quote(label)}-{colour}?style=flat-square">')
        details = []
        if e["summary"]:
            details.append(md_cell(e["summary"]))
        if e["issue_url"]:
            details.append(f"Fixes [#{e['issue']}]({e['issue_url']})")
        sub = f"<br><sub>{' · '.join(details)}</sub>" if details else ""
        rows.append(f"| [{md_cell(e['repo'])}]({e['repo_url']}) | [#{e['number']}]({e['url']}) "
                    f"{md_cell(e['title'])}{sub} | {status} |")
    n = len(entries)
    return (f"Pull requests I've made to other people's projects: {n} so far ({tally}). The status is checked "
            "against GitHub every day.\n\n" + "\n".join(rows))


def render_notebook(entries: list[dict], handle: str) -> str:
    if not entries:
        return "_Nothing yet: an update appears the Monday after a week with new public commits._"
    out = []
    for e in entries[:4]:
        repos = " ".join(f"[`{escape(r)}`]({repo_url(handle, r)})" for r in e.get("repos", []))
        writer = "Claude" if e["writer"] != "deterministic" else "automatic summary"
        meta = " · ".join(x for x in (repos, f"✓ checked · written by {writer}") if x)
        out.append(f"**{e['week']}** · {escape(e['headline'])}  \n{escape(e['body'])}  \n<sub>{meta}</sub>")
    return "\n\n".join(out)


NOTEBOOK_DIAGRAM = """```mermaid
flowchart LR
    A[My public GitHub activity<br/>last 7 days] --> B[Claude writes<br/>a short update]
    B --> C{Do the names and<br/>numbers match?}
    C -- yes --> E[This page]
    C -- no --> D[One retry, with<br/>the problems listed]
    D --> B
    D -. still wrong .-> F[Plain automatic summary]
    F --> E
```"""


def render_readme(profile: dict, notebook: list[dict], oss: list[dict] | None = None) -> str:
    ident, links = profile["identity"], profile["links"]
    handle = ident["handle"]
    by_kind = {p["kind"]: p for p in reversed(profile["publications"])}

    badges = " ".join([
        badge("LinkedIn", "math-191231", "0A66C2", links["linkedin"]),
        badge("Email", "say hi", "EA4335", f"mailto:{links['email']}", "gmail"),
        badge("IEEE", "UCMMT 2021", "00629B", by_kind["Paper"]["url"], "ieee"),
        badge("Patent", "202241031906", "6e7781", by_kind["Patent"]["url"]),
        badge("Playground", "interactive", "1a7f37", links["playground"]),
        badge("This page", "updates itself weekly", "8250df", "#this-week", "anthropic"),
    ])

    rows = profile["card"]["rows"]
    card = [f"| **{rows[0][0]}** | {rows[0][1]} |", "|:--|:--|"]
    card += [f"| **{k}** | {v} |" for k, v in rows[1:]]

    biases = ["| Rule | What it looks like | See it in |", "|:--|:--|:--|"]
    biases += [f"| **{b['prior']}** | {b['practice']} | [`{b['evidence']}`]({repo_url(handle, b['evidence'])}) |"
               for b in profile["biases"]]

    pubs = []
    for p in profile["publications"]:
        title = f"[{p['title']}]({p['url']})" if p.get("url") else f"*{p['title']}*"
        doi = f" · DOI [{p['doi']}](https://doi.org/{p['doi']})" if p.get("doi") else ""
        note = f"  \n  <sub>{p['note']}</sub>" if p.get("note") else ""
        pubs.append(f"- **{p['kind']}** · {title}  \n  {p['authors']} · {p['venue']}{doi}{note}")
    if talks := profile.get("talks"):
        pubs.append(f"\n**Presentations** <sub>{talks['authors']}</sub>\n")
        pubs += [f"- **{date}** · *{title}* · {venue}" for date, title, venue in talks["items"]]
    bibtex = "\n\n".join(p["bibtex"].strip() for p in profile["publications"] if p.get("bibtex"))
    if bibtex:
        pubs.append(f"\n<details>\n<summary><b>BibTeX</b></summary>\n\n```bibtex\n{bibtex}\n```\n\n</details>")

    intro = " ".join(profile["abstract"]["text"].split())

    return f"""<!-- Generated by scripts/build.py from profile.toml. Edit those, not this file. -->

{picture("hero", f"An animated chat window types out an introduction to {ident['name']}, word by word.")}

<p align="center">
{badges}
</p>

{intro}

<b><a href="{links['playground']}">▶ Try the interactive version of this page</a></b>, where you can remix the intro and
search my work.

## About me

{chr(10).join(card)}

## Tech stack

{render_stack(profile)}

## Projects

{render_cards(profile)}

## Open source

{render_open_source(open_source(profile) if oss is None else oss)}

## What I work with

{picture("attention", "Heatmap of which kinds of tools I use in each area of my work, counted from my projects.")}

<sub>If you speak ML: each row is a softmax, so this is basically my attention map.</sub>

## How I build AI tools

A few rules I follow, and where you can see each one.

{chr(10).join(biases)}

## My learning curve

{picture("training", "My path from electronics to machine learning, drawn as a curve that drops as I learn and jumps when I start something new.")}

<sub>Drawn the way ML people plot training. The line is roughly what I don't know yet, and it jumps whenever I take on
something new. The curve is for fun, but the milestones are real.</sub>

## Research, publications & talks

{chr(10).join(pubs)}

## This week

Every Monday a small AI agent reads what I pushed to GitHub and writes a short update here. A checker throws out
anything it can't match to my real activity.

{render_notebook(notebook, handle)}

<details>
<summary><b>How it works</b></summary>

{NOTEBOOK_DIAGRAM}

- Claude only sees that week's activity and replies in a fixed format (a headline, a short update and the projects
  it mentions).
- [`scripts/lab_notebook.py`](scripts/lab_notebook.py) rejects any project I didn't touch that week, any number that
  isn't in the data, and any link. Problems get sent back for one retry.
- If the retry fails too, or there's no API key, a plain automatic summary is posted instead. Quiet weeks get no update.
- [Tests](tests) run on every change.

</details>

---

<sub>This page is generated from <a href="profile.toml"><code>profile.toml</code></a> by
<a href="scripts/build.py"><code>scripts/build.py</code></a> and refreshed by
<a href=".github/workflows/refresh.yml">GitHub Actions</a>: open source status every day, the rest every Monday. Charts are
drawn in-house, with no third-party stats services.</sub>
"""


# ── Playground data (docs/profile.json, read by docs/index.html) ────────────

def md_plain(s: str) -> str:
    """Markdown/inline HTML → plain text, for the in-browser retrieval index."""
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"</?\w+[^>]*>", "", s)
    return " ".join(s.replace("**", "").replace("`", "").replace("*", "").split())


def md_html(s: str) -> str:
    """The small Markdown subset profile.toml uses → escaped HTML."""
    s = escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{escape(m[2])}">{m[1]}</a>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)


def first_url(s: str) -> str:
    m = re.search(r"\]\(([^)\s]+)\)", s)
    return m[1] if m else ""


def prompt_tokens(handle: str, answer: str) -> list[dict]:
    out = []
    for tok in tokenize(answer):
        if tok.sampled:
            word = tok.text.strip()
            options = [word] + tok.alternatives
            probs = candidate_probs(f"{handle}:{word}", len(options))
            out.append({"text": tok.text, "options": [[o, p] for o, p in zip(options, probs)]})
        else:
            out.append({"text": tok.text})
    return out


def site_data(profile: dict, oss: list[dict] | None = None) -> dict:
    ident, handle = profile["identity"], profile["identity"]["handle"]
    oss = open_source(profile) if oss is None else oss
    domains, keys, _, runs = attention_matrix(profile)
    key_ids = [k for k, _ in keys]
    counts = [[0] * len(keys) for _ in domains]
    evidence: dict[str, list[str]] = {}
    for p in profile["projects"]:
        i = domains.index(p["domain"])
        for u in p.get("uses", []):
            counts[i][key_ids.index(u)] += 1
            evidence.setdefault(f"{i},{key_ids.index(u)}", []).append(p["name"])

    ids = run_ids(profile["projects"])
    labels = dict(keys)
    projects = [{
        "id": ids[p["name"]], "name": p["name"], "url": repo_url(handle, p["repo"]), "domain": p["domain"],
        "featured": bool(p.get("featured")), "question": p.get("question", ""), "method": p.get("method", ""),
        "result": p.get("result") or p.get("summary", ""), "stack": p.get("stack", ""), "uses": p.get("uses", []),
    } for p in profile["projects"]]

    cps = profile["checkpoints"]
    ts, raw, _ = loss_curve(profile, cps[0]["when"] - 0.25, cps[-1]["when"])

    prompts = [{"prompt": profile["hero"]["prompt"], "tokens": prompt_tokens(handle, profile["hero"]["answer"])}]
    prompts += [{"prompt": q["prompt"], "tokens": prompt_tokens(handle, q["answer"])}
                for q in profile.get("playground", {}).get("prompts", [])]

    chunks = [{"source": "Abstract", "text": md_plain(profile["abstract"]["text"]), "url": ""}]
    chunks += [{"source": f"Model card · {k}", "text": f"{k}: {md_plain(v)}", "url": first_url(v)}
               for k, v in profile["card"]["rows"][1:]]  # row 0 is just the model id
    chunks += [{"source": f"Experiment · {p['name']}", "url": p["url"],
                "text": " ".join(x for x in (f"{p['name']}.", p["question"], p["method"], p["result"],
                                             "Tags: " + ", ".join(labels[u] for u in p["uses"]) + ".") if x)}
               for p in projects]
    chunks += [{"source": f"Open source · {e['repo']}#{e['number']}", "url": e["url"],
                "text": " ".join(x for x in (f"Open-source pull request to {e['repo']}: {e['title']}.", e["summary"],
                                             f"Status: {e['label']}.") if x)}
               for e in oss]
    chunks += [{"source": f"Inductive bias · {b['prior']}", "text": f"{b['prior']}. {b['practice']}",
                "url": repo_url(handle, b["evidence"])} for b in profile["biases"]]
    chunks += [{"source": f"{p['kind']} · {p['title']}", "url": p.get("url", ""),
                "text": md_plain(f"{p['title']}. {p['authors']}. {p['venue']}. {p.get('note', '')}")}
               for p in profile["publications"]]
    chunks += [{"source": f"Presentation · {date}", "text": f"{title}. {venue}.", "url": ""}
               for date, title, venue in profile.get("talks", {}).get("items", [])]
    chunks += [{"source": f"Training run · {cp.get('date') or cp['when']}", "text": cp["label"], "url": ""}
               for cp in cps]

    return {
        "identity": ident,
        "links": {**profile["links"], "github": f"https://github.com/{handle}",
                  "source": f"https://github.com/{handle}/{handle}"},
        "abstract": md_html(" ".join(profile["abstract"]["text"].split())),
        "prompts": prompts,
        "attention": {"domains": domains, "keys": keys, "counts": counts, "runs": runs,
                      "evidence": evidence, "temperature": profile["attention"].get("temperature", 1.0)},
        "projects": sorted(projects, key=lambda p: (not p["featured"], p["id"]), reverse=False),
        "open_source": [{k: e[k] for k in ("repo", "repo_url", "number", "title", "url", "status", "label",
                                           "opened", "merged", "summary", "issue", "issue_url")} for e in oss],
        "loss": {"t": [round(t, 4) for t in ts], "raw": [round(v, 4) for v in raw]},
        "checkpoints": [{"when": cp["when"], "date": cp.get("date", ""), "label": cp["label"],
                         "note": cp.get("note", "")} for cp in cps],
        "chunks": chunks,
    }


def build(root: Path) -> list[Path]:
    profile = tomllib.loads((root / "profile.toml").read_text(encoding="utf-8"))
    notebook_path = root / "data" / "notebook.json"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8")) if notebook_path.exists() else []
    oss_path = root / "data" / "open_source.json"  # written by scripts/open_source.py
    oss = open_source(profile, json.loads(oss_path.read_text(encoding="utf-8")) if oss_path.exists() else None)

    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    written = []
    for name, render in (("hero", render_hero), ("attention", render_attention), ("training", render_training)):
        for theme_name, theme in THEMES.items():
            path = assets / f"{name}-{theme_name}.svg"
            path.write_text(render(profile, theme), encoding="utf-8")
            written.append(path)
    readme = root / "README.md"
    readme.write_text(render_readme(profile, notebook, oss), encoding="utf-8")
    written.append(readme)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    data = docs / "profile.json"
    data.write_text(json.dumps(site_data(profile, oss), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    written.append(data)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    for path in build(args.root):
        print(f"wrote {path.relative_to(args.root)}")


if __name__ == "__main__":
    main()
