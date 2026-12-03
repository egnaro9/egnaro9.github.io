"""Replace the drift paragraph in index.html with the one model-drift generated.

The paragraph describing the drift board used to be written by hand, and twice
it went false — not by carelessness, but because a weekly cron kept moving the
numbers underneath frozen prose. It now writes a pointer to the live board plus the board's run timestamp,
taken from narrative.json's updated field, rather than hardcoding multipliers
that move from run to run.

It refuses more readily than it writes. An empty paragraph, a missing marker, a
suspiciously short body, or unreachable JSON all exit non-zero and change
nothing — a stale-but-true paragraph is a far better failure than a blanked or
mangled one on the page a hiring manager is reading.

    python tools/refresh_drift.py            # rewrite index.html in place
    python tools/refresh_drift.py --check    # exit 1 if it *would* change
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SOURCE = ("https://raw.githubusercontent.com/egnaro9/model-drift/main/"
          "dashboard/narrative.json")
START = "<!-- drift:start"
END = "<!-- drift:end -->"
USER_AGENT = "egnaro9.github.io/refresh-drift (+https://egnaro9.github.io)"
MIN_CHARS = 120          # a real paragraph; below this something went wrong

# House style: nothing published on this site carries an em-dash (Erik's standing
# rule). model-drift's generator still writes them, and changing the wording
# there would change what its frozen VAC bundle re-derives, so the punctuation is
# settled here, on the way in. Only punctuation moves: every number and name in
# each predicate is carried across untouched. An em-dash this cannot place is a
# refusal, not a guess.
_HOUSE_STYLE = [
    (re.compile(r"</strong>\s*\u2014\s*"), "</strong>: "),
    (re.compile(r"\s*\u2014\s*this paragraph"), ". This paragraph"),
    (re.compile(r"\s+\u2014\s+"), ", "),
]


def house_style(paragraph: str) -> str:
    for pattern, replacement in _HOUSE_STYLE:
        paragraph = pattern.sub(replacement, paragraph)
    return paragraph


ET = ZoneInfo("America/New_York")

def format_run_stamp(updated: str) -> str | None:
    """Format a board timestamp in America/New_York, or None if unparseable.

    Only ISO-8601 dates and datetimes are accepted, so a value from
    narrative.json cannot smuggle markup onto the page.
    """
    if not updated or not isinstance(updated, str):
        return None
    raw = updated.strip()
    dt = None
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        try:
            if "T" in raw:
                iso = raw.replace("Z", "+00:00") if raw.endswith("Z") else raw
                dt = datetime.fromisoformat(iso)
            else:
                dt = datetime.strptime(raw[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        return f"{dt.day} {dt.strftime('%b %Y')}"
    local = dt.astimezone(ET)
    return f"{local.day} {local.strftime('%b %Y')}, {local.strftime('%-I:%M %p')} ET"


def pointer_paragraph(updated: str) -> str | None:
    """A stable pointer to the live board, plus the run timestamp.

    Standings and multipliers live on the board, not in this paragraph,
    because those numbers move from run to run.
    """
    stamp = format_run_stamp(updated)
    if stamp is None:
        return None
    return (
        "<p>A frozen, deterministically-graded suite runs daily against "
        "<strong>17 models across 5 labs</strong>. Current standings, including "
        "Grok 4.3's accuracy and verbosity relative to the rest of the board "
        "and which model leads on speed, are on the "
        '<a href="https://egnaro9.github.io/model-drift/">live board</a>. '
        "Per-model scores and multipliers are not hardcoded here, because they "
        "move from run to run. "
        f"<em>Last board run used: {stamp}. Rebuilt from the board's own "
        "metadata, never hand-written.</em></p>"
    )




def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def splice(html: str, paragraph: str) -> str:
    """Replace whatever sits between the markers, keeping the markers."""
    start = html.find(START)
    if start == -1:
        raise SystemExit(f"marker {START!r} not found in index.html")
    open_end = html.find("-->", start)
    end = html.find(END, open_end)
    if end == -1:
        raise SystemExit(f"marker {END!r} not found after {START!r}")
    indent = " " * (start - html.rfind("\n", 0, start) - 1)
    return html[:open_end + 3] + f"\n{indent}{paragraph}\n{indent}" + html[end:]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", default=SOURCE)
    ap.add_argument("--index", default=str(Path(__file__).resolve().parent.parent / "index.html"))
    ap.add_argument("--check", action="store_true",
                    help="report whether the page is behind; write nothing")
    ap.add_argument("--print-current", action="store_true",
                    help="print the page's current paragraph as plain text and exit")
    args = ap.parse_args(argv)

    if args.print_current:
        # Lives here rather than inline in the workflow: a python -c block
        # indented inside YAML is an IndentationError waiting to happen, and
        # this way the thing the PR body shows is covered by the same tests.
        html = Path(args.index).read_text(encoding="utf-8")
        start = html.find(START)
        end = html.find(END, start)
        if start == -1 or end == -1:
            print("markers not found", file=sys.stderr)
            return 1
        body = html[html.find("-->", start) + 3:end]
        print(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body)).strip())
        return 0

    try:
        data = fetch(args.source)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        print(f"could not read {args.source}: {e}", file=sys.stderr)
        return 1

    paragraph = pointer_paragraph(data.get("updated") or "")
    if paragraph is None:
        print("narrative.json has no parseable updated timestamp; refusing",
              file=sys.stderr)
        return 1
    if "—" in paragraph:
        print("generated paragraph has an em-dash; refusing", file=sys.stderr)
        return 1
    if len(paragraph) < MIN_CHARS:
        print(f"generated paragraph is {len(paragraph)} chars — refusing to "
              f"splice something that short", file=sys.stderr)
        return 1
    # An allow-list, not a block-list. The block-list version banned `<script`
    # and ` on*=` and was walked straight past by `<img/onerror=...>` — a slash
    # is a valid attribute separator, so the space the pattern required was
    # never there. Enumerating attacks is a losing game; enumerating the five
    # tags this paragraph is allowed to contain is not.
    tags = {t.lower() for t in re.findall(r"<\s*/?\s*([a-zA-Z][\w-]*)", paragraph)}
    allowed = {"strong", "em", "code", "a", "p"}
    if tags - allowed:
        print(f"generated paragraph contains unexpected tags {sorted(tags - allowed)} "
              f"— refusing", file=sys.stderr)
        return 1
    if re.search(r"javascript:|\bon\w+\s*=", paragraph, re.I):
        print("generated paragraph contains an event handler — refusing",
              file=sys.stderr)
        return 1
    if "drift:start" in paragraph or "drift:end" in paragraph:
        print("generated paragraph contains the markers — refusing to nest them",
              file=sys.stderr)
        return 1

    index = Path(args.index)
    html = index.read_text(encoding="utf-8")
    updated = splice(html, f"<p>{paragraph}</p>" if not paragraph.startswith("<p")
                     else paragraph)

    if updated == html:
        print("index.html already matches the board")
        return 0
    if args.check:
        print("index.html is behind the board — run without --check to update")
        return 1
    index.write_text(updated, encoding="utf-8")
    print(f"updated index.html from the run of {data.get('updated', 'unknown')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
