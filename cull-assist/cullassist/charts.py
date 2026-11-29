"""Small histograms (inline SVG) for the contact sheet, with the current threshold lines drawn
on them, so you can see where your lines fall among this session's shots."""

import math
from html import escape

WIDTH, HEIGHT = 560, 150
LEFT, RIGHT, TOP, BOTTOM = 34, 14, 36, 26


def bins_for(values, low, high, count, log):
    if log:
        low, high = math.log10(max(low, 1e-6)), math.log10(max(high, 1e-6))
    edges = [low + (high - low) * i / count for i in range(count + 1)]
    tally = [0] * count
    for v in values:
        x = math.log10(max(v, 1e-6)) if log else v
        i = min(count - 1, max(0, int((x - low) / (high - low) * count))) if high > low else 0
        tally[i] += 1
    if log:
        edges = [10 ** e for e in edges]
    return edges, tally


def ticks_for(low, high, log):
    """Round numbers along the bottom: powers of ten on a log scale, else ends and middle."""
    if not log:
        return [low, (low + high) / 2, high]
    ticks, p = [], 10 ** math.ceil(math.log10(low))
    while p <= high:
        ticks.append(p)
        p *= 10
    return ticks


def label(value):
    return f"{value:.2f}".rstrip("0").rstrip(".") if value < 1 else f"{value:,.0f}"


def histogram(title, values, lines, low, high, log=False, count=32, note=""):
    """values: numbers; lines: [(value, words, css class)]. Returns an HTML figure."""
    if not values:
        return f'<figure class="chart"><figcaption><b>{escape(title)}</b> No shots to show.</figcaption></figure>'
    edges, tally = bins_for(values, low, high, count, log)
    plot_w, plot_h = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    tallest = max(tally) or 1
    step = plot_w / count

    def x_of(value):
        if log:
            value, lo, hi = math.log10(max(value, 1e-6)), math.log10(max(low, 1e-6)), math.log10(high)
        else:
            lo, hi = low, high
        return LEFT + max(0.0, min(1.0, (value - lo) / (hi - lo))) * plot_w

    parts = [f'<line class="axis" x1="{LEFT}" y1="{TOP + plot_h}" x2="{LEFT + plot_w}" y2="{TOP + plot_h}"/>',
             f'<text class="tick" x="{LEFT - 6}" y="{TOP + 4}" text-anchor="end">{tallest}</text>']
    for i, n in enumerate(tally):
        if not n:
            continue
        h = max(2.0, n / tallest * plot_h)
        x = LEFT + i * step + 1
        tip = f"{label(edges[i])} to {label(edges[i + 1])}: {n} shot{'s' if n != 1 else ''}"
        parts.append(f'<path class="bar" d="{bar_path(x, TOP + plot_h, step - 2, h)}"><title>{tip}</title></path>')
    ticks = ticks_for(low, high, log)
    for i, tick in enumerate(ticks):
        anchor = "start" if i == 0 else "end" if i == len(ticks) - 1 else "middle"
        parts.append(f'<text class="tick" x="{x_of(tick):.1f}" y="{HEIGHT - 8}" text-anchor="{anchor}">{label(tick)}</text>')
    for row, (value, words, css) in enumerate(sorted(lines)):
        x = x_of(value)
        y = TOP - 8 - 13 * (row % 2)  # alternate rows so neighbouring labels don't overlap
        parts.append(f'<line class="limit {css}" x1="{x:.1f}" y1="{y + 3}" x2="{x:.1f}" y2="{TOP + plot_h}"/>')
        parts.append(f'<text class="limit-label" x="{x + 4:.1f}" y="{y}">{escape(words)}</text>')
    svg = (f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(title)}: '
           f'{len(values)} shots">{"".join(parts)}</svg>')
    caption = f"<b>{escape(title)}</b> {escape(note)}" if note else f"<b>{escape(title)}</b>"
    return f'<figure class="chart"><figcaption>{caption}</figcaption>{svg}</figure>'


def bar_path(x, base, w, h):
    """A bar with 2px rounded top corners, square on the baseline."""
    r = min(2.0, w / 2, h)
    return (f"M{x:.1f},{base:.1f} V{base - h + r:.1f} Q{x:.1f},{base - h:.1f} {x + r:.1f},{base - h:.1f} "
            f"H{x + w - r:.1f} Q{x + w:.1f},{base - h:.1f} {x + w:.1f},{base - h + r:.1f} V{base:.1f} Z")
