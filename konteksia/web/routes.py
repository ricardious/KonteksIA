from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

from flask import Blueprint, Response, flash, redirect, render_template, request, send_file, url_for
from werkzeug.datastructures import ImmutableMultiDict

from konteksia.core.models import ExtractedTable
from konteksia.core.options import ExtractionMode, ExtractionOptions, TableStrategy
from konteksia.core.processor import extract_pdf_context

from .rendering import render_pages
from .state import get_result, save_result

bp = Blueprint("web", __name__)


@bp.get("/")
def index() -> str:
    return render_template("index.html", result=None, options=_default_options())


@bp.post("/extract")
def extract() -> Response | str:
    uploaded = request.files.get("pdf")
    if uploaded is None or uploaded.filename is None or uploaded.filename == "":
        flash("Debes subir un PDF.", "error")
        return redirect(url_for("web.index"))

    try:
        options = _options_from_form(request.form)
        result = extract_pdf_context(uploaded.read(), uploaded.filename, options=options)
    except Exception as exc:
        flash(f"Error al procesar PDF: {exc}", "error")
        return redirect(url_for("web.index"))

    result_id = save_result(result)
    rendered_pages = render_pages(result.page_chunks, result_id, result.images)

    return render_template(
        "index.html",
        result=result,
        result_id=result_id,
        rendered_pages=rendered_pages,
        options=options,
        manifest_json=json.dumps(result.manifest, ensure_ascii=False, indent=2),
    )


@bp.get("/results/<result_id>/zip")
def download_zip(result_id: str) -> Response:
    result = get_result(result_id)
    if result is None:
        return Response("Resultado expirado", status=404)

    return send_file(
        BytesIO(result.zip_data),
        as_attachment=True,
        download_name="konteksia_output.zip",
        mimetype="application/zip",
    )


@bp.get("/results/<result_id>/images/<filename>")
def image(result_id: str, filename: str) -> Response:
    result = get_result(result_id)
    if result is None:
        return Response("Resultado expirado", status=404)

    for image in result.images:
        if image.filename == filename:
            mimetype = _image_mimetype(filename)
            return Response(image.data, mimetype=mimetype)

    return Response("Imagen no encontrada", status=404)


@bp.get("/results/<result_id>/tables/<table_name>.csv")
def table_csv(result_id: str, table_name: str) -> Response:
    result = get_result(result_id)
    if result is None:
        return Response("Resultado expirado", status=404)

    table = _find_table(result.tables, table_name)
    if table is None:
        return Response("Tabla no encontrada", status=404)

    return send_file(
        BytesIO(table.csv_data),
        as_attachment=True,
        download_name=f"{table_name}.csv",
        mimetype="text/csv",
    )


@bp.get("/results/<result_id>/tables/<table_name>.xlsx")
def table_xlsx(result_id: str, table_name: str) -> Response:
    result = get_result(result_id)
    if result is None:
        return Response("Resultado expirado", status=404)

    table = _find_table(result.tables, table_name)
    if table is None or table.xlsx_data is None:
        return Response("Tabla no encontrada", status=404)

    return send_file(
        BytesIO(table.xlsx_data),
        as_attachment=True,
        download_name=f"{table_name}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@bp.get("/results/<result_id>/manifest")
def manifest(result_id: str) -> Response:
    result = get_result(result_id)
    if result is None:
        return Response("Resultado expirado", status=404)
    return Response(json.dumps(result.manifest, ensure_ascii=False, indent=2), mimetype="application/json")


@bp.get("/results/<result_id>/chunks")
def chunks(result_id: str) -> Response:
    result = get_result(result_id)
    if result is None:
        return Response("Resultado expirado", status=404)
    return Response(result.retrieval_index_jsonl, mimetype="application/json")


def _default_options() -> ExtractionOptions:
    return ExtractionOptions()


def _options_from_form(form: ImmutableMultiDict[str, str]) -> ExtractionOptions:
    mode_raw = str(form.get("mode", "fidelity"))
    table_strategy_raw = str(form.get("table_strategy", "lines_strict"))

    mode: ExtractionMode = mode_raw if mode_raw in {"quick", "fidelity", "ocr"} else "fidelity"
    table_strategy: TableStrategy = (
        table_strategy_raw if table_strategy_raw in {"lines_strict", "lines", "text", "explicit"} else "lines_strict"
    )

    dpi = int(form.get("dpi", 170))
    margins = float(form.get("margins", 0.0))
    image_size_limit = float(form.get("image_size_limit", 0.05))
    extract_words = form.get("extract_words") == "on"
    page_separators = form.get("page_separators") == "on"

    return ExtractionOptions(
        mode=mode,
        dpi=dpi,
        margins=margins,
        table_strategy=table_strategy,
        extract_words=extract_words,
        page_separators=page_separators,
        image_size_limit=image_size_limit,
    )


def _find_table(tables: list[ExtractedTable], table_name: str) -> ExtractedTable | None:
    for table in tables:
        if table.name == table_name:
            return table
    return None


def _image_mimetype(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    if suffix == ".gif":
        return "image/gif"
    if suffix == ".bmp":
        return "image/bmp"
    if suffix == ".tiff":
        return "image/tiff"
    return "image/png"
