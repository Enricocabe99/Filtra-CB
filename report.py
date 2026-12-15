"""Tabelle riassuntive delle sollecitazioni massime: RTF, PDF, Excel e TXT."""
from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from filtro import COMPONENTI, INVILUPPO, massimi, riepilogo

VOCI = [v[0] for v in INVILUPPO]
NOTA = ("Fx min e Fx max sono gli estremi con segno (negativo = compressione). Le altre colonne riportano "
        "il valore massimo in modulo, con il suo segno. I massimi di una riga non sono contemporanei.")


def _unita(doc, voce):
    return doc.unita[2] if voce.startswith("M") else doc.unita[1]


def _quota(a, r):
    return a.quota_inizio + r.x


def _num(v):
    testo = f"{v:.2f}"
    return "0.00" if testo == "-0.00" else testo


def _etichetta(per):
    return "Pilastro (aste)" if per == "pilastro" else "Asta"


def righe_massimi(doc, scelte, per="pilastro"):
    """Dizionari con valore, combinazione e posizione di ogni massimo."""
    esito = []
    for nome, sezione, mx in riepilogo(doc, scelte, per):
        d = {_etichetta(per): nome, "Sezione": sezione}
        for v in VOCI:
            a, r, val = mx[v]
            d[f"{v} ({_unita(doc, v)})"] = val
            d[f"NC {v}"] = r.nc
        esito.append(d)
    return esito


def righe_concomitanti(doc, scelte, per="pilastro"):
    """Per ogni massimo, le altre cinque sollecitazioni della stessa combinazione e sezione."""
    gruppi = [("Tutti", "", massimi(scelte))] if per == "tutti" else riepilogo(doc, scelte, per)
    esito = []
    for nome, _, mx in gruppi:
        for v in VOCI:
            a, r, _ = mx[v]
            d = {} if per == "tutti" else {_etichetta(per): nome}
            d |= {"Massimo di": v, "Asta": a.numero, "NC": r.nc,
                  f"x ({doc.unita[0]})": r.x, f"Quota dal piede ({doc.unita[0]})": _quota(a, r)}
            d |= {f"{c} ({_unita(doc, c)})": r.valori[k] for k, c in enumerate(COMPONENTI)}
            esito.append(d)
    return esito


def _celle_massimi(doc, scelte, per):
    """Intestazione e righe di testo; ogni cella numerica ha due righe: valore e provenienza."""
    testa = [_etichetta(per), "Sez."] + [f"{v}\n{_unita(doc, v)}" for v in VOCI]
    corpo = []
    for nome, sezione, mx in riepilogo(doc, scelte, per):
        riga = [nome, sezione]
        for v in VOCI:
            a, r, val = mx[v]
            riga.append(f"{_num(val)}\nNC {r.nc} q {_quota(a, r):g}")
        corpo.append(riga)
    return testa, corpo


def _celle_assoluti(doc, scelte):
    righe = righe_concomitanti(doc, scelte, "tutti")
    testa = [k.replace(" (", "\n(") for k in righe[0]]
    corpo = [[_num(v) if " (kN" in k or k[:2] in COMPONENTI else f"{v:g}" if isinstance(v, float) else str(v)
              for k, v in d.items()] for d in righe]
    return testa, corpo


# ------------------------------------------------------------------------------- RTF

def _rtf(testo):
    testo = testo.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    testo = "".join(c if ord(c) < 128 else f"\\u{ord(c)}?" for c in testo)
    return testo.replace("\n", "\\line ")


def _tabella_rtf(testa, corpo, larghezze):
    def riga(celle, intestazione=False):
        out = ["\\trowd" + ("\\trhdr" if intestazione else "") + "\\trgaph60\\trkeep"]
        destra = 0
        for w in larghezze:
            destra += int(w * 567)  # cm -> twip
            bordo = "".join(f"\\clbrdr{l}\\brdrs\\brdrw5" for l in "tlbr")
            out.append(f"\\clvertalc{bordo}" + ("\\clcbpat2" if intestazione else "") + f"\\cellx{destra}")
        for i, c in enumerate(celle):
            prima, _, resto = c.partition("\n")
            testo = _rtf(prima)
            if intestazione:
                testo = "\\b " + _rtf(c) + "\\b0"
            elif resto:
                testo = f"{testo}\\line {{\\fs12 {_rtf(resto)}}}"
            allinea = "\\ql" if i == 0 and not intestazione else "\\qc"
            out.append(f"\\pard\\intbl{allinea}\\sb30\\sa30\\f0\\fs16 {testo}\\cell")
        return "\n".join(out) + "\\row\n"
    return riga(testa, True) + "".join(riga(r) for r in corpo)


def riepilogo_rtf(doc, scelte, descrizione, per="pilastro") -> bytes:
    """Documento RTF A4 orizzontale: massimi assoluti e massimi di ogni pilastro."""
    ta, ca = _celle_assoluti(doc, scelte)
    tm, cm_ = _celle_massimi(doc, scelte, per)
    testo = (
        "{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0\\fswiss Arial;}}\n"
        "{\\colortbl;\\red0\\green0\\blue0;\\red225\\green229\\blue235;}\n"
        "\\paperw16840\\paperh11907\\landscape\\margl850\\margr850\\margt850\\margb850\n"
        "{\\footer\\pard\\qr\\f0\\fs14 Pag. \\chpgn\\par}\n"
        f"\\pard\\f0\\fs28\\b Sollecitazioni massime nei pilastri\\b0\\par\n"
        f"\\pard\\sa160\\fs18 {_rtf(descrizione)}\\par\n"
        "\\pard\\sa80\\keepn\\fs20\\b Massimi assoluti e sollecitazioni concomitanti\\b0\\par\n"
        + _tabella_rtf(ta, ca, [2.4, 1.6, 1.8, 1.6, 2.6] + [2.4] * 6) +
        "\\pard\\sb240\\sa80\\keepn\\f0\\fs20\\b Massimi per " + ("pilastro" if per == "pilastro" else "asta") +
        "\\b0\\par\n"
        + _tabella_rtf(tm, cm_, [3.0, 1.8] + [3.1] * 7) +
        f"\\pard\\sb120\\f0\\fs16 {_rtf(NOTA)} NC = combinazione, q = quota dal piede del pilastro "
        f"({doc.unita[0]}).\\par\n}}"
    )
    return testo.encode("ascii")


# ------------------------------------------------------------------------------- PDF

def riepilogo_pdf(doc, scelte, descrizione, per="pilastro") -> bytes:
    stili = getSampleStyleSheet()
    buf = BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                            title="Sollecitazioni massime nei pilastri")

    def tabella(testa, corpo, larghezze):
        t = Table([testa] + corpo, colWidths=[w * cm for w in larghezze], repeatRows=1)
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e1e5eb")),
            ("FONTSIZE", (0, 0), (-1, -1), 8), ("LEADING", (0, 0), (-1, -1), 9.5),
            ("ALIGN", (1, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa3af")),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return t

    pdf.build([
        Paragraph("Sollecitazioni massime nei pilastri", stili["Title"]),
        Paragraph(escape(descrizione), stili["Normal"]),
        Paragraph("Massimi assoluti e sollecitazioni concomitanti", stili["Heading3"]),
        tabella(*_celle_assoluti(doc, scelte), [2.4, 1.6, 1.8, 1.6, 3.0] + [2.4] * 6),
        Paragraph(f"Massimi per {per}", stili["Heading3"]),
        tabella(*_celle_massimi(doc, scelte, per), [3.0, 1.8] + [3.1] * 7),
        Spacer(1, 0.3 * cm),
        Paragraph(f"{NOTA} NC = combinazione, q = quota dal piede del pilastro ({doc.unita[0]}).",
                  stili["Normal"]),
    ])
    return buf.getvalue()


# ----------------------------------------------------------------------- Excel e TXT

def riepilogo_xlsx(doc, scelte, descrizione, per="pilastro") -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    fogli = (("Massimi", righe_massimi(doc, scelte, per), NOTA),
             ("Concomitanti", righe_concomitanti(doc, scelte, per),
              "Ogni riga e' una combinazione reale: le sei sollecitazioni agiscono insieme."))
    for titolo, righe, nota in fogli:
        ws = wb.create_sheet(titolo)
        ws["A1"], ws["A2"] = descrizione, nota
        ws["A1"].font = Font(bold=True)
        chiavi = list(righe[0])
        ws.append([])
        ws.append(chiavi)
        for d in righe:
            ws.append([int(v) if isinstance(v, str) and v.isdigit() else v for v in d.values()])
        for c in ws[4]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="E1E5EB")
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for j, k in enumerate(chiavi, 1):
            ws.column_dimensions[get_column_letter(j)].width = 17 if j == 1 else 8 if k.startswith("NC") else 12
            forza = k[:2] in COMPONENTI
            for c in ws[get_column_letter(j)][4:]:
                c.alignment = Alignment(horizontal="left" if j == 1 else "center")
                if forza:
                    c.number_format = "0.00"
        ws.freeze_panes = "B5"
        ws.auto_filter.ref = f"A4:{get_column_letter(len(chiavi))}{ws.max_row}"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def riepilogo_txt(doc, scelte, per="pilastro") -> bytes:
    righe = righe_massimi(doc, scelte, per)
    testo = ["\t".join(righe[0])] + ["\t".join(str(v) for v in d.values()) for d in righe]
    return "\r\n".join(testo).encode("utf-8")
