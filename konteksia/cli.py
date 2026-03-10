from __future__ import annotations

import argparse
from pathlib import Path

from .core.options import ExtractionOptions
from .core.processor import extract_pdf_context


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="KonteksIA CLI")
    parser.add_argument("pdf", type=Path, help="Path to input PDF")
    parser.add_argument("--mode", choices=["quick", "fidelity", "ocr"], default="fidelity")
    parser.add_argument("--dpi", type=int, default=170)
    parser.add_argument("--margins", type=float, default=0.0)
    parser.add_argument(
        "--table-strategy",
        choices=["lines_strict", "lines", "text", "explicit"],
        default="lines_strict",
    )
    parser.add_argument("--extract-words", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("konteksia_output.zip"))
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    pdf_path: Path = args.pdf
    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path}")

    options = ExtractionOptions(
        mode=args.mode,
        dpi=args.dpi,
        margins=args.margins,
        table_strategy=args.table_strategy,
        extract_words=args.extract_words,
    )

    result = extract_pdf_context(pdf_path.read_bytes(), pdf_path.name, options=options)
    args.output.write_bytes(result.zip_data)
    print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
