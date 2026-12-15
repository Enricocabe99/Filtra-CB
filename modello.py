"""
Modello SAF (.xlsx) esportato da MasterSap: lettura, confronto con le aste del file di
sollecitazioni e figure. I numeri di asta e di nodo sono quelli del modello, mai rinumerati.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

import openpyxl
import plotly.graph_objects as go

from filtro import Asta, Documento

_RE_NOME = re.compile(r"\bE(\d+)\s+G(\d+)\b")  # "Pilastro E34 G1" = asta 34 del gruppo 1
_PER_METRO = {"m": 1, "cm": 100, "mm": 1000}

BLU, ROSSO, GRIGIO, ARANCIO = "#2f6fde", "#d92d20", "#9aa3af", "#f59e0b"


@dataclass(eq=False)
class AstaSaf:
    nome: str
    numero: int
    gruppo: int
    pilastro: bool
    ni: int | None
    nf: int | None
    p1: tuple[float, float, float]
    p2: tuple[float, float, float]
    sezione: tuple[float, ...]   # lati in m, solo per sezioni rettangolari

    @property
    def lunghezza(self) -> float:
        return sum((b - a) ** 2 for a, b in zip(self.p1, self.p2)) ** 0.5


@dataclass(eq=False)
class Confronto:
    trovate: dict[int, AstaSaf]        # id(Asta) -> asta del SAF
    problemi: list[tuple[Asta, str]]   # aste del file che non tornano, col motivo
    mancanti: list[AstaSaf]            # pilastri degli stessi gruppi assenti dal file
    capovolte: list[Asta]              # aste che vanno dall'alto verso il basso


# --------------------------------------------------------------------------- lettura

def _tabella(wb, nome):
    if nome not in wb.sheetnames:
        raise ValueError(f"Non sembra un file SAF: manca il foglio '{nome}'.")
    righe = wb[nome].iter_rows(values_only=True)
    # "Coordinate X [m]" -> "Coordinate X"
    testa = [re.sub(r"\s*\[.*\]$", "", str(c or "")).strip() for c in next(righe, ())]
    return [dict(zip(testa, r)) for r in righe if r and r[0] is not None]


def _numero_nodo(nome):
    m = re.search(r"(\d+)\s*$", str(nome))
    return int(m[1]) if m else None


def leggi_saf(dati: bytes) -> list[AstaSaf]:
    try:
        wb = openpyxl.load_workbook(BytesIO(dati), data_only=True)
    except Exception as e:
        raise ValueError("Il file non si apre come SAF (.xlsx).") from e
    try:
        nodi = {str(r["Name"]): tuple(float(r[f"Coordinate {c}"]) for c in "XYZ")
                for r in _tabella(wb, "StructuralPointConnection")}
        sezioni = {}
        if "StructuralCrossSection" in wb.sheetnames:
            for r in _tabella(wb, "StructuralCrossSection"):
                if r.get("Shape") == "Rectangle":
                    sezioni[r["Name"]] = tuple(
                        float(v) / 1000 for v in str(r.get("Parameters", "")).split(";") if v.strip())
        aste = []
        for r in _tabella(wb, "StructuralCurveMember"):
            m = _RE_NOME.search(str(r["Name"]))
            estremi = [n.strip() for n in str(r["Nodes"]).split(";")]
            if not m or estremi[0] not in nodi or estremi[-1] not in nodi:
                continue
            aste.append(AstaSaf(
                str(r["Name"]), int(m[1]), int(m[2]), r.get("Type") == "Column",
                _numero_nodo(estremi[0]), _numero_nodo(estremi[-1]),
                nodi[estremi[0]], nodi[estremi[-1]], sezioni.get(r.get("Cross section"), ())))
    except (KeyError, TypeError) as e:
        raise ValueError(f"File SAF incompleto o con colonne diverse dal previsto ({e}).") from e
    if not any(a.pilastro for a in aste):
        raise ValueError("Nel file SAF non ci sono pilastri con nomi del tipo 'Pilastro E1 G1'.")
    return aste


# ------------------------------------------------------------------------- confronto

def confronta(doc: Documento, saf: list[AstaSaf]) -> Confronto:
    """Abbina per numero e gruppo, poi controlla nodi, lunghezza e sezione."""
    per_numero = {(a.numero, a.gruppo): a for a in saf if a.pilastro}
    metro = _PER_METRO.get(doc.unita[0], 100)
    esito = Confronto({}, [], [], [])
    for a in doc.aste:
        if not a.righe:
            continue
        s = per_numero.get((a.numero, a.gruppo))
        if s is None:
            esito.problemi.append((a, "non esiste nel modello SAF"))
            continue
        esito.trovate[id(a)] = s
        motivi = []
        if a.ni is not None and (a.ni, a.nf) != (s.ni, s.nf):
            motivi.append(f"nodi {a.ni}-{a.nf} nel file, {s.ni}-{s.nf} nel SAF")
        # con una sola x (file gia' filtrato) la lunghezza non si puo' controllare
        if len(a.ascisse) > 1 and abs(a.lunghezza / metro - s.lunghezza) > 0.011:
            motivi.append(f"lunghezza {a.lunghezza / metro:.2f} m nel file, {s.lunghezza:.2f} m nel SAF")
        if a.b and a.h and len(s.sezione) == 2 and \
                any(abs(u - v) > 0.001 for u, v in zip(sorted((a.b, a.h)), sorted(s.sezione))):
            motivi.append(f"sezione {a.b * 100:.0f}x{a.h * 100:.0f} nel file, "
                          f"{s.sezione[0] * 100:.0f}x{s.sezione[1] * 100:.0f} nel SAF")
        if motivi:
            esito.problemi.append((a, "; ".join(motivi)))
        if s.p1[2] > s.p2[2]:
            esito.capovolte.append(a)
    gruppi = {a.gruppo for a in doc.aste}
    usate = {id(s) for s in esito.trovate.values()}
    esito.mancanti = [s for s in per_numero.values() if s.gruppo in gruppi and id(s) not in usate]
    return esito


# ---------------------------------------------------------------------------- figure

def _linee(aste, piano=False):
    x, y, z = [], [], []
    for a in aste:
        x += [a.p1[0], a.p2[0], None]
        y += [a.p1[1], a.p2[1], None]
        z += [a.p1[2], a.p2[2], None]
    return dict(x=x, y=y) if piano else dict(x=x, y=y, z=z)


def _pilastri(doc, confronto):
    """(pilastro, aste SAF trovate dal basso in alto, colore, testo del riquadro)."""
    errate = {id(a) for a, _ in confronto.problemi}
    for p in doc.pilastri:
        trovate = [confronto.trovate[id(a)] for a in p.aste if id(a) in confronto.trovate]
        if not trovate:
            continue
        colore = ROSSO if any(id(a) in errate for a in p.aste) else BLU
        dettagli = "<br>".join(f"asta {s.numero}: nodi {s.ni}-{s.nf}, {s.lunghezza:.2f} m" for s in trovate)
        yield p, trovate, colore, f"<b>Aste {p.nome}</b><br>{dettagli}"


def _etichetta(pilastro):
    return "+".join(str(a.numero) for a in pilastro.aste)


def figura_pianta(doc, saf, confronto, evidenziati=None, contesto=True) -> go.Figure:
    """Pianta con il numero di ogni pilastro. `evidenziati`: pilastri scelti (None = tutti)."""
    fig = go.Figure()
    if contesto:
        fig.add_scatter(**_linee([a for a in saf if not a.pilastro], piano=True), mode="lines",
                        line=dict(color=GRIGIO, width=1), opacity=0.6, hoverinfo="skip")
    punti = list(_pilastri(doc, confronto))
    accesi = [evidenziati is None or any(p is e for e in evidenziati) for p, *_ in punti]
    fig.add_scatter(
        x=[t[0].p1[0] for _, t, _, _ in punti], y=[t[0].p1[1] for _, t, _, _ in punti],
        mode="markers+text", text=[f"<b>{_etichetta(p)}</b>" for p, *_ in punti], textposition="top center",
        textfont=dict(size=13), hovertext=[h for *_, h in punti], hoverinfo="text",
        marker=dict(symbol="square", size=12, color=[c for _, _, c, _ in punti],
                    opacity=[1 if a else 0.25 for a in accesi]))
    fig.update_layout(height=480, margin=dict(l=10, r=10, t=20, b=10), showlegend=False,
                      xaxis=dict(title="X (m)", zeroline=False),
                      yaxis=dict(title="Y (m)", zeroline=False, scaleanchor="x"))
    return fig


def figura_3d(doc, saf, confronto, scelte=(), evidenziati=None, contesto=True, per_asta=False) -> go.Figure:
    """Vista 3D con i numeri delle aste e, in arancio, le sezioni tenute dal filtro."""
    fig = go.Figure()
    if contesto:
        fig.add_scatter3d(**_linee([a for a in saf if not a.pilastro]), mode="lines",
                          line=dict(color=GRIGIO, width=2), opacity=0.7, hoverinfo="skip", name="Altre aste")
    tx, ty, tz, testi, suggerimenti = [], [], [], [], []
    for p, trovate, colore, dettagli in _pilastri(doc, confronto):
        acceso = evidenziati is None or any(p is e for e in evidenziati)
        fig.add_scatter3d(**_linee(trovate), mode="lines", line=dict(color=colore, width=8),
                          opacity=1 if acceso else 0.2, hovertext=dettagli, hoverinfo="text", name=p.nome)
        if per_asta:
            for s in trovate:
                m = [(a + b) / 2 for a, b in zip(s.p1, s.p2)]
                tx.append(m[0]), ty.append(m[1]), tz.append(m[2])
                testi.append(str(s.numero)), suggerimenti.append(dettagli)
        else:
            cima = max((q for s in trovate for q in (s.p1, s.p2)), key=lambda q: q[2])
            tx.append(cima[0]), ty.append(cima[1]), tz.append(cima[2] + 0.5)
            testi.append(_etichetta(p)), suggerimenti.append(dettagli)
    fig.add_scatter3d(x=tx, y=ty, z=tz, mode="text", text=[f"<b>{t}</b>" for t in testi],
                      textposition="middle right" if per_asta else "top center",
                      textfont=dict(size=13), hovertext=suggerimenti, hoverinfo="text", name="Numeri")
    sezioni = {}
    metro = _PER_METRO.get(doc.unita[0], 100)
    for a, r in scelte:
        s = confronto.trovate.get(id(a))
        if s is not None and s.lunghezza:
            t = min(r.x / metro / s.lunghezza, 1)
            sezioni[id(a), r.x] = ([u + (v - u) * t for u, v in zip(s.p1, s.p2)],
                                   f"asta {a.numero}, x = {r.x:g} {doc.unita[0]}")
    if sezioni:
        punti = [v[0] for v in sezioni.values()]
        fig.add_scatter3d(x=[q[0] for q in punti], y=[q[1] for q in punti], z=[q[2] for q in punti],
                          mode="markers", marker=dict(size=5, color=ARANCIO), name="Sezioni tenute",
                          hovertext=[v[1] for v in sezioni.values()], hoverinfo="text")
    # altezza amplificata: i capannoni sono larghi e bassi, i pilastri sarebbero illeggibili
    mostrate = [a for a in saf if contesto or a.pilastro]
    lati = [max(max(a.p1[i], a.p2[i]) for a in mostrate) - min(min(a.p1[i], a.p2[i]) for a in mostrate)
            for i in range(3)]
    grande = max(lati[0], lati[1], 1)
    vuoto = dict(showbackground=False, zeroline=False)
    fig.update_layout(
        height=600, margin=dict(l=0, r=0, t=0, b=0), showlegend=False, uirevision="fissa",
        scene=dict(aspectmode="manual",
                   aspectratio=dict(x=max(lati[0] / grande, 0.2) * 2.1, y=max(lati[1] / grande, 0.2) * 2.1,
                                    z=max(min(lati[2] / grande * 5.2, 1.05), 0.4)),
                   camera=dict(eye=dict(x=-0.7, y=-1.5, z=0.9), projection=dict(type="orthographic")),
                   xaxis=dict(title="X (m)", **vuoto), yaxis=dict(title="Y (m)", **vuoto),
                   zaxis=dict(title="Z (m)", **vuoto)))
    return fig
