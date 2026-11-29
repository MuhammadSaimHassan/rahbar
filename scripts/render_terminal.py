#!/usr/bin/env python3
"""Render a command and its real output as a terminal-style PNG for the report appendix.

    python scripts/render_terminal.py --cmd "kubectl get pods" --text out.txt --out shot.png

The text is the captured stdout/stderr of the command; nothing is edited except that very
long outputs are cut (with a visible "... N more lines" marker) and long lines are wrapped.
"""
from __future__ import annotations

import argparse
import textwrap
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "C:/Windows/Fonts/consola.ttf"
BOLD = "C:/Windows/Fonts/consolab.ttf"
BG, FG, PROMPT, DIM, BAR = (12, 12, 12), (204, 204, 204), (97, 214, 214), (130, 130, 130), (45, 45, 48)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cmd", required=True, action="append", help="command line(s) shown at the prompt")
    ap.add_argument("--text", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--title", default="Windows PowerShell")
    ap.add_argument("--cols", type=int, default=150)
    ap.add_argument("--max-lines", type=int, default=70)
    ap.add_argument("--head", type=int, default=0, help="with --max-lines: keep this many first lines, rest from the end")
    args = ap.parse_args()

    raw = args.text.read_text(encoding="utf-8", errors="replace").replace("\t", "    ").rstrip().splitlines()
    lines: list[tuple[str, tuple[int, int, int]]] = []
    for c in args.cmd:
        for i, part in enumerate(textwrap.wrap("PS E:\\rahbar> " + c, args.cols, break_long_words=True,
                                                 break_on_hyphens=False) or [""]):
            lines.append((part, PROMPT))
    body = []
    for line in raw:
        body.extend(textwrap.wrap(line, args.cols, break_long_words=True, break_on_hyphens=False,
                                  drop_whitespace=False) or [""])
    if len(body) > args.max_lines:
        cut = len(body) - args.max_lines
        if args.head:
            body = body[:args.head] + [f"... ({cut} more lines) ..."] + body[-(args.max_lines - args.head):]
        else:
            body = body[:args.max_lines] + [f"... ({cut} more lines) ..."]
    lines += [(b, DIM if b.startswith("... (") and b.endswith("more lines) ...")
               else PROMPT if b.startswith("PS E:\\rahbar> ") else FG) for b in body]
    lines.append(("PS E:\\rahbar> ", PROMPT))

    font = ImageFont.truetype(FONT, 15)
    bold = ImageFont.truetype(BOLD, 14)
    cw = font.getbbox("M")[2]
    lh = 19
    width = cw * args.cols + 28
    height = 34 + lh * len(lines) + 16
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 28], fill=BAR)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    d.text((12, 6), f"{args.title}  (kubectl context: rahbar)", font=bold, fill=FG)
    d.text((width - 12 - bold.getlength(stamp), 6), stamp, font=bold, fill=DIM)
    y = 36
    for text, color in lines:
        d.text((14, y), text, font=font, fill=color)
        y += lh
    args.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(args.out, optimize=True)
    print(f"{args.out}  {width}x{height}  {len(lines)} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
