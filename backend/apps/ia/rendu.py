"""Génération des fichiers Word et PDF à partir des fiches (aucune dépendance Django)."""
import io
import os
import re

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _net(valeur):
    return _CTRL.sub("", str(valeur if valeur is not None else ""))


def _latin1(texte):
    for ancien, nouveau in (
        ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"),
        ("…", "..."), ("œ", "oe"), ("Œ", "OE"), ("\u00a0", " "), ("€", "EUR"), ("•", "-"),
    ):
        texte = texte.replace(ancien, nouveau)
    return texte.encode("latin-1", "replace").decode("latin-1")


def _lignes(element):
    """Couples (libellé, valeur) non vides d'une fiche."""
    return [(l, _net(v)) for l, v in element["champs"] if v not in (None, "", "—")]


def vers_docx(titre, elements, auteur, horodatage):
    from docx import Document as Docx

    d = Docx()
    d.add_heading(_net(f"JDoc APMF - {titre}"), level=0)
    d.add_paragraph(_net(f"Généré le {horodatage} par {auteur} - {len(elements)} document(s)."))

    if len(elements) > 1:
        d.add_heading("Sommaire", level=1)
        t = d.add_table(rows=1, cols=4)
        t.style = "Table Grid"
        for i, entete in enumerate(("Titre", "Nature", "Étape", "Publication")):
            t.rows[0].cells[i].text = entete
            t.rows[0].cells[i].paragraphs[0].runs[0].bold = True
        for e in elements:
            r = e["resume"]
            cellules = t.add_row().cells
            for i, v in enumerate((r["titre"], r["nature"], r["etape"], r["publication"])):
                cellules[i].text = _net(v or "—")

    for e in elements:
        d.add_heading(_net(e["titre"]), level=1)
        t = d.add_table(rows=0, cols=2)
        t.style = "Table Grid"
        for libelle, valeur in _lignes(e):
            cellules = t.add_row().cells
            cellules[0].text = _net(libelle)
            cellules[0].paragraphs[0].runs[0].bold = True
            cellules[1].text = valeur
        if e["relations"]:
            d.add_heading("Relations juridiques", level=2)
            for relation in e["relations"]:
                d.add_paragraph(_net(relation), style="List Bullet")

    tampon = io.BytesIO()
    d.save(tampon)
    return tampon.getvalue()


_POLICES = [
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    (r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrib.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def _police(pdf):
    for normal, gras in _POLICES:
        if os.path.exists(normal):
            pdf.add_font("ia", "", normal)
            pdf.add_font("ia", "B", gras if os.path.exists(gras) else normal)
            return "ia", True
    return "helvetica", False


def vers_pdf(titre, elements, auteur, horodatage):
    from fpdf import FPDF

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=15)
    police, unicode_ok = _police(pdf)

    def txt(valeur):
        valeur = _net(valeur)
        return valeur if unicode_ok else _latin1(valeur)

    pdf.add_page()
    pdf.set_font(police, "B", 16)
    pdf.multi_cell(0, 8, txt(f"JDoc APMF - {titre}"), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(police, "", 9)
    pdf.multi_cell(
        0, 5, txt(f"Généré le {horodatage} par {auteur} - {len(elements)} document(s)."),
        align="L", new_x="LMARGIN", new_y="NEXT",
    )
    pdf.ln(4)

    if len(elements) > 1:
        pdf.set_font(police, "B", 12)
        pdf.multi_cell(0, 7, txt("Sommaire"), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(police, "", 9)
        for e in elements:
            r = e["resume"]
            ligne = f"- {r['titre']} ({r['nature']}) - {r['etape'] or '—'} - {r['publication'] or 'non publié'}"
            pdf.multi_cell(0, 5, txt(ligne), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    for e in elements:
        pdf.set_font(police, "B", 13)
        pdf.multi_cell(0, 7, txt(e["titre"]), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(2)
        for libelle, valeur in _lignes(e):
            pdf.set_font(police, "B", 10)
            pdf.write(5.5, txt(f"{libelle} : "))
            pdf.set_font(police, "", 10)
            pdf.write(5.5, txt(valeur))
            pdf.ln(6)
        if e["relations"]:
            pdf.ln(1)
            pdf.set_font(police, "B", 10)
            pdf.multi_cell(0, 6, txt("Relations juridiques"), align="L", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font(police, "", 10)
            for relation in e["relations"]:
                pdf.multi_cell(0, 5.5, txt(f"- {relation}"), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(6)

    return bytes(pdf.output())