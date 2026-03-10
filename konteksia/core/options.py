from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ExtractionMode = Literal["quick", "fidelity", "ocr"]
TableStrategy = Literal["lines_strict", "lines", "text", "explicit"]


@dataclass(frozen=True)
class ExtractionOptions:
    mode: ExtractionMode = "fidelity"
    dpi: int = 170
    margins: float = 0.0
    table_strategy: TableStrategy = "lines_strict"
    extract_words: bool = False
    page_separators: bool = False
    image_size_limit: float = 0.05

    def normalized(self) -> "ExtractionOptions":
        dpi = max(72, min(self.dpi, 300))
        margins = max(0.0, min(self.margins, 200.0))
        image_size_limit = max(0.0, min(self.image_size_limit, 0.95))

        if self.mode == "quick":
            return ExtractionOptions(
                mode=self.mode,
                dpi=min(dpi, 120),
                margins=margins,
                table_strategy="lines_strict",
                extract_words=False,
                page_separators=self.page_separators,
                image_size_limit=image_size_limit,
            )

        if self.mode == "ocr":
            return ExtractionOptions(
                mode=self.mode,
                dpi=max(dpi, 220),
                margins=margins,
                table_strategy=self.table_strategy,
                extract_words=True,
                page_separators=self.page_separators,
                image_size_limit=image_size_limit,
            )

        return ExtractionOptions(
            mode=self.mode,
            dpi=dpi,
            margins=margins,
            table_strategy=self.table_strategy,
            extract_words=self.extract_words,
            page_separators=self.page_separators,
            image_size_limit=image_size_limit,
        )

    def cache_suffix(self) -> str:
        return (
            f"mode={self.mode}|dpi={self.dpi}|m={self.margins}|"
            f"tbl={self.table_strategy}|words={int(self.extract_words)}|"
            f"sep={int(self.page_separators)}|img={self.image_size_limit}"
        )
