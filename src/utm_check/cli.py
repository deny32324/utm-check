"""Command-line interface for utm-check."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys

from . import __version__
from .core import DEFAULT_REQUIRED, audit, fix_url

URL_COLUMNS = ("url", "final url", "final_url", "finalurl", "link", "final urls")


def read_urls(text: str, column: str | None = None, force_csv: bool = False) -> list[tuple[int, str]]:
    """Read URLs from plain text (one per line) or CSV with a URL column.

    Returns (line_number, url) pairs; blank lines and '#' comments are skipped.
    """
    lines = text.splitlines()
    first = lines[0] if lines else ""
    looks_csv = force_csv or column is not None or first.strip().strip('"').lower() in URL_COLUMNS or (
        "," in first or ";" in first or "\t" in first
    ) and not first.lstrip().lower().startswith(("http://", "https://"))
    if looks_csv:
        try:
            dialect = csv.Sniffer().sniff(first, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.reader(io.StringIO(text), dialect)
        header = [h.strip().lower() for h in next(reader, [])]
        wanted = [column.lower()] if column else list(URL_COLUMNS)
        idx = next((header.index(w) for w in wanted if w in header), None)
        if idx is None:
            raise ValueError(f"no URL column found in CSV header {header}; use --column")
        out = []
        for n, row in enumerate(reader, start=2):
            if idx < len(row) and row[idx].strip():
                out.append((n, row[idx].strip()))
        return out
    return [(n, ln.strip()) for n, ln in enumerate(lines, start=1)
            if ln.strip() and not ln.lstrip().startswith("#")]


def format_report(result: dict, show_clean: bool = False) -> str:
    out = []
    for r in result["results"]:
        if not r["issues"] and not show_clean:
            continue
        mark = "OK " if not r["issues"] else ("ERR" if any(i["level"] == "error" for i in r["issues"]) else "WRN")
        out.append(f"[{mark}] line {r['line']}: {r['url']}")
        for i in r["issues"]:
            out.append(f"      {i['level']:<7} {i['code']:<22} {i['message']}")
    cons = result["consistency"]
    if cons:
        out.append("")
        out.append("Consistency: same value written differently across URLs")
        for key, groups in cons.items():
            for g in groups:
                variants = ", ".join(f"{v!r} x{n}" for v, n in sorted(g["variants"].items()))
                out.append(f"  {key}: {variants}")
    s = result["summary"]
    out.append("")
    out.append(f"{s['urls']} URLs checked: {s['clean']} clean, "
               f"{s['errors']} errors, {s['warnings']} warnings, "
               f"{sum(len(g) for g in cons.values())} inconsistent value groups")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="utm-check",
        description="Audit UTM-tagged URLs for analytics hygiene (GA4-friendly).",
    )
    p.add_argument("file", help="text file with one URL per line, or CSV with a URL column ('-' for stdin)")
    p.add_argument("--require", default=",".join(DEFAULT_REQUIRED),
                   help="comma-separated required parameters (default: %(default)s)")
    p.add_argument("--allow-medium", default="", help="comma-separated extra utm_medium values to accept")
    p.add_argument("--column", help="CSV column holding the URLs (auto-detected by default)")
    p.add_argument("--csv", action="store_true", help="force CSV parsing")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--fix", metavar="OUT", help="write corrected URLs, one per line, to OUT")
    p.add_argument("--all", action="store_true", help="also list URLs without issues")
    p.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.file == "-":
            text = sys.stdin.read()
        else:
            with open(args.file, encoding="utf-8-sig") as fh:
                text = fh.read()
        urls = read_urls(text, args.column, args.csv or args.file.lower().endswith(".csv"))
    except (OSError, ValueError) as exc:
        print(f"utm-check: error: {exc}", file=sys.stderr)
        return 2

    require = tuple(r.strip().lower() for r in args.require.split(",") if r.strip())
    extra = frozenset(m.strip().lower() for m in args.allow_medium.split(",") if m.strip())
    result = audit(urls, require, extra)

    if args.fix:
        with open(args.fix, "w", encoding="utf-8") as fh:
            fh.writelines(fix_url(u) + "\n" for _, u in urls)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_report(result, args.all))
        if args.fix:
            print(f"Corrected URLs written to {args.fix}")

    s = result["summary"]
    return 1 if s["errors"] or (args.strict and s["warnings"]) else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
