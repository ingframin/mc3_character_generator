"""Render the character sheet as PDF from an original HTML template.

The layout is our own (templates/sheet_pdf.html), so no third-party PDF
template is needed: xhtml2pdf converts the rendered HTML to PDF directly.
Rendering uses jinja2 directly, so it works without Flask and is shared by
the webapp and the desktop app.
"""
import io
import os

import jinja2
from xhtml2pdf.pisa import pisaDocument

import derived_stats
import tables

TEMPLATE_DIR = os.path.join(tables.app_dir(), "templates")

_env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
                          autoescape=True)


def sheet_context(c) -> dict:
    """Build the template context for the character sheet."""
    attributes = []
    for a in tables.attributes():
        skills = []
        for name in a["skills"]:
            s = c.skills.get(name)
            trained = bool(s and (s.expertise or s.focus or s.signature))
            skills.append({
                "name": name,
                "expertise": s.expertise if s else 0,
                "focus": s.focus if s else 0,
                "signature": bool(s and s.signature),
                "trained": trained,
            })
        attributes.append({
            "name": a["name"],
            "value": c.attributes[a["name"]],
            "skills": skills,
        })

    talent_skill = {}
    for tree in tables.talents():
        for t in tree["talents"]:
            talent_skill.setdefault(t["name"], tree["skill"])

    talents = [{"name": t, "skill": talent_skill.get(t, "")}
               for t in c.talents]
    talent_rows = [talents[i:i + 2] for i in range(0, len(talents), 2)]

    return {
        "c": c,
        "attributes": attributes,
        "derived": derived_stats.derive(c),
        "talents": talents,
        "talent_rows": talent_rows,
    }


def html_to_pdf(html: str) -> bytes:
    """Convert an HTML document to PDF bytes."""
    out = io.BytesIO()
    status = pisaDocument(io.BytesIO(html.encode("utf-8")), dest=out,
                          encoding="utf-8", raise_exception=True)
    if status.err:
        raise RuntimeError(f"PDF generation failed: {status.err}")
    return out.getvalue()


def render_pdf(character) -> bytes:
    """Render the character sheet PDF (works without Flask)."""
    html = _env.get_template("sheet_pdf.html").render(**sheet_context(character))
    return html_to_pdf(html)
