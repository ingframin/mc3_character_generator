"""The two downloads both frontends offer: the JSON export and the PDF sheet.

The lifepath pages and the archive pages hand out the same files, so the
response shape, the download name and the "could not render" page live here
instead of in each view. Names come from player input (the archive edit form),
so the download name is sanitised and the failure page escapes the message
rather than pasting it into HTML.
"""

import json

from flask import Response
from markupsafe import escape
from werkzeug.utils import secure_filename


def download_name(name: str, fallback: str = "character") -> str:
    """A safe attachment name from a character's name."""
    return secure_filename(name or "") or fallback


def json_download(payload: dict, name: str) -> Response:
    """An attachment holding the lifepath export (the restore source)."""
    return Response(
        json.dumps(payload, indent=2), mimetype="application/json",
        headers={"Content-Disposition":
                 f'attachment; filename="{download_name(name)}.json"'})


def pdf_download(character, name: str, back_url: str,
                 back_label: str) -> Response:
    """The character sheet as a PDF attachment.

    xhtml2pdf is imported only when a sheet is exported (it is the slowest
    import in the app), and a rendering failure becomes a page with the
    message instead of a traceback in the browser.
    """
    import pdf_sheet
    try:
        data = pdf_sheet.render_pdf(character)
    except Exception as exc:  # noqa: BLE001 - the message is shown to the user
        return Response(
            "<h1>Could not generate the PDF</h1>"
            f"<p>{escape(str(exc))}</p>"
            f'<p><a href="{escape(back_url)}">{escape(back_label)}</a></p>',
            mimetype="text/html", status=500)
    return Response(
        data, mimetype="application/pdf",
        headers={"Content-Disposition":
                 f'attachment; filename="{download_name(name)}.pdf"'})
