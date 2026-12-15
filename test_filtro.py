"""Prove su un file inventato con un pilastro diviso in due aste (1 + 3) e uno intero (2)."""
from io import BytesIO

import openpyxl
import pytest

import filtro
import modello
import report

P = "\\pard\\plain\\s1\\f0\\fs14\\ql "


def _asta(n, ni, nf, ascisse):
    out = [f"\\pard\\plain\\s1\\f0\\fs14\\b\\ql ASTA NUM. {n}\\pard\\plain\\s1\\f0\\fs14"
           f"      NI {ni}    NF {nf}    SEZ.  Rp  B= 0.500  H= 0.600  (pilastro)\\par",
           "\\par", P + " NC     x         Fx        Fy          Fz         Mx         My         Mz\\par",
           P + "       cm                   kN                              kN*m           \\par", "\\par"]
    for x in ascisse:
        for nc, s in (("3", 1), ("76A", -2), ("76B", 1.5)):
            v = [-100 * n + x / 10, s * n, s * 2, s * 0.5, s * (10 - x / 100), s * 3]
            out.append(P + f"{nc:>3}{x:6d}" + "".join(f"{k:11.3f}" for k in v) + "\\par")
        out.append("\\par")
    return out


RTF = "\r\n".join(["{\\rtf1\\ansi\\deff0", "{\\fonttbl{\\f0\\fmodern Courier New;}}",
                   "\\sectd \\pard\\plain", "\\par", "\\pard\\plain\\s3\\b\\qc AMV s.r.l.\\par",
                   "\\pard\\plain\\s3\\b\\qc Via San Lorenzo, 106\\par", "\\par", P + "Lavoro:    modello\\par", P + "Elemento:  PILASTRO     Gruppo:    1\\par",
                   *_asta(1, 1, 5, (0, 200, 400)), *_asta(2, 2, 6, (0, 300, 600)),
                   *_asta(3, 5, 7, (0, 100, 200)), "\\par}"]).encode("latin-1")


@pytest.fixture
def doc():
    return filtro.leggi(RTF)


def test_lettura(doc):
    assert [p.nome for p in doc.pilastri] == ["1 + 3", "2"]
    assert {p.altezza for p in doc.pilastri} == {600}
    assert doc.aste[0].righe[1].nc == "76A"


def test_senza_filtro_il_file_resta_identico(doc):
    assert filtro.scrivi_filtrato(doc, filtro.seleziona(doc), titolo=True) == RTF


@pytest.mark.parametrize("criterio, attese", [
    ({"x": [0]}, {(1, 0), (2, 0), (3, 0)}),
    ({"x": [200, 300]}, {(1, 200), (2, 300), (3, 200)}),
    ({"quote": [0]}, {(1, 0), (2, 0)}),
    ({"quote": [400]}, {(1, 400), (3, 0)}),
    ({"posizioni": ["fine"]}, {(1, 400), (2, 600), (3, 200)}),
])
def test_filtro(doc, criterio, attese):
    uscita = filtro.scrivi_filtrato(doc, filtro.seleziona(doc, **criterio))
    riletto = filtro.leggi(uscita)
    assert {(a.numero, r.x) for a in riletto.aste for r in a.righe} == attese
    assert all(a.righe for a in riletto.aste)
    assert uscita.count(b"{") == uscita.count(b"}") and uscita.endswith(b"}")


def test_titolo_tolto(doc):
    uscita = filtro.scrivi_filtrato(doc, filtro.seleziona(doc))
    assert b"AMV" not in uscita and b"San Lorenzo" not in uscita
    assert b"Lavoro:" in uscita and b"\\sectd" in uscita


def test_massimi_con_segno_e_combinazione(doc):
    m = filtro.massimi(filtro.seleziona(doc, quote=[0]))
    a, r, v = m["Mx"]
    assert (r.nc, v) == ("76A", -1.0)
    assert m["Fx min"][2] == -200 and m["Fx max"][2] == -100


def test_report(doc):
    s = filtro.seleziona(doc)
    assert report.riepilogo_rtf(doc, s, "prova").startswith(b"{\\rtf1")
    assert report.riepilogo_pdf(doc, s, "prova").startswith(b"%PDF")
    assert report.riepilogo_xlsx(doc, s, "prova").startswith(b"PK")


def test_file_sbagliato():
    with pytest.raises(ValueError):
        filtro.leggi(b"niente tabelle")


def _saf(nodi_asta_3=("N5", "N7"), z_cima=6.0):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "StructuralPointConnection"
    for r in [("Name", "Coordinate X [m]", "Coordinate Y [m]", "Coordinate Z [m]"), ("N1", 0, 0, 0),
              ("N5", 0, 0, 4), ("N7", 0, 0, z_cima), ("N2", 8, 0, 0), ("N6", 8, 0, 6)]:
        ws.append(r)
    ws = wb.create_sheet("StructuralCurveMember")
    for r in [("Name", "Type", "Cross section", "Nodes"), ("Pilastro E3 G1", "Column", "S", "; ".join(nodi_asta_3)),
              ("Pilastro E1 G1", "Column", "S", "N1; N5"), ("Pilastro E2 G1", "Column", "S", "N2; N6"),
              ("Trave E1 G2", "Beam", "S", "N7; N6"), ("Pilastro E9 G4", "Column", "S", "N7; N6")]:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return modello.leggi_saf(buf.getvalue())


def test_modello_corrispondente(doc):
    saf = _saf()
    c = modello.confronta(doc, saf)
    assert not c.problemi and not c.mancanti and not c.capovolte
    assert {a.numero: c.trovate[id(a)].nome for a in doc.aste} == {n: f"Pilastro E{n} G1" for n in (1, 2, 3)}
    testi = modello.figura_pianta(doc, saf, c).data[-1].text
    assert testi == ("<b>1+3</b>", "<b>2</b>")
    f3 = modello.figura_3d(doc, saf, c, filtro.seleziona(doc, quote=[400]))
    assert list(f3.data[-1].z) == [4, 4]


def test_modello_diverso(doc):
    c = modello.confronta(doc, _saf(z_cima=7.0))
    assert [a.numero for a, _ in c.problemi] == [3] and "lunghezza" in c.problemi[0][1]
    c = modello.confronta(doc, _saf(("N7", "N5")))
    assert "nodi" in c.problemi[0][1] and [a.numero for a in c.capovolte] == [3]


def test_saf_sbagliato():
    with pytest.raises(ValueError):
        modello.leggi_saf(b"non e' un excel")
