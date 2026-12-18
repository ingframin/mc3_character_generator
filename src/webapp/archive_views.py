"""Archive views: store, browse, search, edit and visualise saved characters.

A blueprint keeps the archive feature out of webapp/app.py: the routes only
translate HTTP to and from the archive store (src/archive.py) and the
lifepath controller, exactly like the lifepath routes do. Registered on the
app in webapp/app.py as ``app.register_blueprint(archive_bp)``; every page
is under ``/archive``.
"""

import json

from flask import Blueprint, Response, redirect, render_template, request, url_for

import archive as store
import derived_stats
from errors import DecisionError
from lifepath import Lifepath
from webapp.session import sessions

bp = Blueprint("archive", __name__, url_prefix="/archive")


def _archived_lifepath(row: dict) -> Lifepath:
    """Rebuild the archived character's lifepath (deterministic replay),
    with the archived columns overlaid so edits made in the archive show."""
    lifepath = Lifepath.from_dict(row["json_data"])
    store.apply_archive_columns(lifepath.character, row)
    return lifepath


@bp.route("/")
def list():
    """The archive list with the search form (GET, so it is bookmarkable)."""
    q = request.args.get("q", "").strip()
    faction = request.args.get("faction", "").strip()
    rows = store.list_characters(search=q, faction=faction)
    return render_template("archive.html", rows=rows, q=q, faction=faction,
                           factions=store.faction_filter())


@bp.route("/save")
def save():
    """Archive the character of the current session (one click from the sheet)."""
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    cid = store.save(lifepath)
    return redirect(url_for("archive.detail", cid=cid))


@bp.route("/stats")
def stats():
    """Visualisation of the whole archive (CSS bar charts, no dependencies)."""
    return render_template("archive_stats.html", stats=store.stats())


@bp.route("/<int:cid>")
def detail(cid):
    """One archived character: full sheet view plus the edit form."""
    try:
        row = store.get(cid)
        lifepath = _archived_lifepath(row)
    except DecisionError as exc:
        return render_template("archive.html", rows=store.list_characters(),
                               q="", faction="", factions=store.faction_filter(),
                               error=str(exc))
    return render_template("archive_detail.html", row=row, c=lifepath.character,
                           derived=derived_stats.derive(lifepath.character),
                           done=lifepath.done, error="", saved={})


@bp.route("/<int:cid>/edit", methods=["POST"])
def edit(cid):
    """Apply the edit form; on a validation error the detail page re-renders
    with the message and the posted values."""
    fields = {key: request.form.get(key, "") for key in store.EDITABLE_FIELDS}
    try:
        row = store.update(cid, fields)
        lifepath = _archived_lifepath(row)
    except (DecisionError, ValueError) as exc:
        try:
            row = store.get(cid)
            lifepath = _archived_lifepath(row)
        except DecisionError:
            return redirect(url_for("archive.list"))
        return render_template("archive_detail.html", row=row,
                               c=lifepath.character,
                               derived=derived_stats.derive(lifepath.character),
                               done=lifepath.done, error=str(exc),
                               saved=fields)
    return redirect(url_for("archive.detail", cid=cid))


@bp.route("/<int:cid>/delete", methods=["POST"])
def delete(cid):
    try:
        store.delete(cid)
    except DecisionError:
        pass
    return redirect(url_for("archive.list"))


@bp.route("/<int:cid>/load", methods=["POST"])
def load(cid):
    """Load the archived character back into the editor session."""
    try:
        row = store.get(cid)
        sessions.current = _archived_lifepath(row)
    except DecisionError:
        return redirect(url_for("archive.list"))
    return redirect(url_for("character_sheet"))


@bp.route("/<int:cid>/export")
def export_json(cid):
    """Download the archived character as the same JSON as /export."""
    try:
        row = store.get(cid)
    except DecisionError as exc:
        return Response(f"<h1>{exc}</h1>", mimetype="text/html", status=404)
    name = (row["name"] or "character").replace(" ", "_")
    return Response(json.dumps(row["json_data"], indent=2),
                    mimetype="application/json",
                    headers={"Content-Disposition":
                             f'attachment; filename="{name}.json"'})


@bp.route("/<int:cid>/export.pdf")
def export_pdf(cid):
    """Download the archived character's sheet as PDF (same as /sheet.pdf)."""
    try:
        row = store.get(cid)
        lifepath = _archived_lifepath(row)
    except DecisionError as exc:
        return Response(f"<h1>{exc}</h1>", mimetype="text/html", status=404)
    # xhtml2pdf/reportlab are only imported when a sheet is exported
    import pdf_sheet
    try:
        data = pdf_sheet.render_pdf(lifepath.character)
    except Exception as exc:  # noqa: BLE001 - the message is shown to the user
        return Response(
            f"<h1>Could not generate the PDF</h1>"
            f"<p>{exc}</p>"
            f'<p><a href="{url_for("archive.detail", cid=cid)}">Back to the archived character</a></p>',
            mimetype="text/html", status=500)
    name = (row["name"] or "character").replace(" ", "_")
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="{name}.pdf"'})
