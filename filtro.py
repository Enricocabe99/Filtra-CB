"""
Lettura e filtro delle tabelle di sollecitazioni esportate da MasterSap (.rtf o .txt).

Il file originale non viene riscritto: si tengono o si tolgono righe intere, quindi
intestazioni, caratteri, margini e numeri del file filtrato restano quelli di MasterSap.

Uso da riga di comando:
    python filtro.py Carichi.rtf --elenco             # mostra le quote disponibili
    python filtro.py Carichi.rtf --x 0                # x = 0 di ogni asta
    python filtro.py Carichi.rtf --x 0 345 690
    python filtro.py Carichi.rtf --posizione fine     # inizio | intermedia | fine
    python filtro.py Carichi.rtf --quota 0            # quota dal piede del pilastro
"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

COMPONENTI = ("Fx", "Fy", "Fz", "Mx", "My", "Mz")
POSIZIONI = ("inizio", "intermedia", "fine")
TOLLERANZA = 0.5  # cm: le x del file sono arrotondate al centimetro

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_RE_RIGA = re.compile(rf"^\s*(\d+[A-Za-z]*)\s+({_NUM})" + rf"\s+({_NUM})" * 6 + r"\s*$")
_RE_ASTA = re.compile(r"ASTA\s+NUM\.\s*(\d+)(.*)")
_RE_GRUPPO = re.compile(r"Gruppo:\s*(\d+)")
_RE_UNITA = re.compile(r"^\s*(mm|cm|m)\s+(\S+)\s+(\S+)\s*$")
_RE_CONTROLLO = re.compile(r"\\[a-z]+-?\d* ?")


@dataclass(eq=False)
class Riga:
    nc: str          # combinazione completa, es. "76A"
    x: float         # ascissa locale dell'asta, come nel file
    valori: tuple    # (Fx, Fy, Fz, Mx, My, Mz) con segno
    indice: int      # numero di riga nel file


@dataclass(eq=False)
class Asta:
    numero: int
    gruppo: int | None
    indice: int
    ni: int | None = None
    nf: int | None = None
    b: float | None = None
    h: float | None = None
    tipo: str = ""
    righe: list[Riga] = field(default_factory=list)
    pilastro: "Pilastro | None" = field(default=None, repr=False)
    quota_inizio: float = 0.0   # quota del nodo iniziale dal piede del pilastro

    @property
    def ascisse(self) -> list[float]:
        return sorted({r.x for r in self.righe})

    @property
    def lunghezza(self) -> float:
        return max(self.ascisse, default=0.0)

    def posizione(self, x: float) -> str:
        xs = self.ascisse
        if x == xs[0]:
            return "inizio"
        return "fine" if x == xs[-1] else "intermedia"


@dataclass(eq=False)
class Pilastro:
    """Aste consecutive (nodo finale di una = nodo iniziale della successiva)."""
    aste: list[Asta]

    @property
    def nome(self) -> str:
        return " + ".join(str(a.numero) for a in self.aste)

    @property
    def altezza(self) -> float:
        return sum(a.lunghezza for a in self.aste)


@dataclass(eq=False)
class Documento:
    righe_file: list[str]
    codifica: str
    rtf: bool
    aste: list[Asta]
    pilastri: list[Pilastro]
    unita: tuple[str, str, str]          # lunghezza, forza, momento
    non_riconosciute: list[int]          # righe che sembrano dati ma non sono leggibili

    def ascisse(self) -> list[float]:
        return sorted({r.x for a in self.aste for r in a.righe})

    def quote(self) -> list[float]:
        return sorted({a.quota_inizio + r.x for a in self.aste for r in a.righe})


# --------------------------------------------------------------------------- lettura

def _testo(riga: str, rtf: bool) -> str:
    """Testo visibile della riga, senza i comandi RTF."""
    if rtf:
        riga = _RE_CONTROLLO.sub("", riga).replace("{", "").replace("}", "")
    return riga.strip("\r\n")


def _collega(aste: list[Asta]) -> list[Pilastro]:
    """Ricompone i pilastri divisi in piu' aste. Se un nodo e' ambiguo non collega."""
    utili = [a for a in aste if a.righe and a.ni is not None and "pilastro" in a.tipo.lower()]
    da_ni, n_fine = {}, Counter(a.nf for a in utili)
    for a in utili:
        da_ni.setdefault(a.ni, []).append(a)

    def successiva(a):
        s = da_ni.get(a.nf, [])
        return s[0] if len(s) == 1 and n_fine[a.nf] == 1 else None

    ha_precedente = {id(s) for a in utili if (s := successiva(a))}
    pilastri = []
    for a in aste:
        if not a.righe or id(a) in ha_precedente:
            continue
        catena, quota, corrente = [], 0.0, a
        while corrente is not None and corrente.pilastro is None:
            corrente.quota_inizio = quota
            quota += corrente.lunghezza
            catena.append(corrente)
            if len(catena) == 1:
                p = Pilastro(catena)
            corrente.pilastro = p
            corrente = successiva(corrente) if corrente in utili else None
        if catena:
            pilastri.append(p)
    for a in aste:  # anelli chiusi: non sono pilastri, ogni asta resta da sola
        if a.righe and a.pilastro is None:
            a.pilastro = Pilastro([a])
            pilastri.append(a.pilastro)
    return pilastri


def leggi(dati: bytes) -> Documento:
    """Legge il contenuto di un .rtf (o .txt) di MasterSap."""
    codifica = "utf-16" if dati[:2] in (b"\xff\xfe", b"\xfe\xff") else "latin-1"
    contenuto = dati.decode(codifica)
    rtf = contenuto.lstrip().startswith("{\\rtf")
    righe_file = contenuto.splitlines(keepends=True) if codifica == "utf-16" else \
        re.findall(r"[^\n]*\n|[^\n]+", contenuto)

    aste, sospette, gruppo, unita = [], [], None, ("cm", "kN", "kN*m")
    for i, grezza in enumerate(righe_file):
        testo = _testo(grezza, rtf)
        if m := _RE_RIGA.match(testo):
            if aste:
                aste[-1].righe.append(
                    Riga(m[1], float(m[2]), tuple(float(m[k]) for k in range(3, 9)), i))
            continue
        if m := _RE_ASTA.search(testo):
            a = Asta(int(m[1]), gruppo, i)
            if n := re.search(r"\bNI\s+(\d+)\s+NF\s+(\d+)", m[2]):
                a.ni, a.nf = int(n[1]), int(n[2])
            if n := re.search(r"B=\s*([\d.]+)", m[2]):
                a.b = float(n[1])
            if n := re.search(r"H=\s*([\d.]+)", m[2]):
                a.h = float(n[1])
            if n := re.search(r"\(([^)]*)\)\s*$", m[2]):
                a.tipo = n[1]
            aste.append(a)
        elif m := _RE_GRUPPO.search(testo):
            gruppo = int(m[1])
        elif m := _RE_UNITA.match(testo):
            unita = (m[1], m[2], m[3])
        elif aste and len(re.findall(r"\d+\.\d+", testo)) >= 4:
            sospette.append(i + 1)

    if not any(a.righe for a in aste):
        raise ValueError(
            "Nessuna tabella di sollecitazioni trovata. Serve il file esportato da MasterSap "
            "(righe 'ASTA NUM.' con colonne NC, x, Fx ... Mz), non risalvato con Word.")
    return Documento(righe_file, codifica, rtf, aste, _collega(aste), unita, sospette)


# ---------------------------------------------------------------------------- filtro

def seleziona(doc: Documento, *, x=None, posizioni=None, quote=None, aste=None) -> list[tuple[Asta, Riga]]:
    """
    Sezioni da tenere. Usare un solo criterio:
      x          ascisse locali come nella tabella (ripartono da 0 su ogni asta)
      posizioni  "inizio", "intermedia", "fine" di ogni asta
      quote      quote dal piede del pilastro, sommando le aste consecutive
    Senza criterio tiene tutte le sezioni. `aste` e' una collezione di oggetti Asta.
    """
    if sum(c is not None for c in (x, posizioni, quote)) > 1:
        raise ValueError("Indicare un solo criterio tra x, posizioni e quote.")
    ammesse = None if aste is None else {id(a) for a in aste}

    def vicino(v, elenco):
        return any(abs(v - e) <= TOLLERANZA for e in elenco)

    scelte = []
    for a in doc.aste:
        if ammesse is not None and id(a) not in ammesse:
            continue
        tenute = {
            s for s in a.ascisse
            if (x is None or vicino(s, x))
            and (posizioni is None or a.posizione(s) in posizioni)
            and (quote is None or vicino(a.quota_inizio + s, quote))
        }
        scelte += [(a, r) for r in a.righe if r.x in tenute]
    return scelte


def _righe_titolo(doc: Documento) -> set[int]:
    """Titolo del produttore (AMV, indirizzo, telefono) e righe vuote prima di 'Lavoro:'."""
    titolo = set()
    for i, riga in enumerate(doc.righe_file):
        if not _testo(riga, doc.rtf).lstrip().startswith("Lavoro:"):
            continue
        blocco, j = [], i - 1
        while j >= 0:
            grezza = doc.righe_file[j]
            centrata = "\\qc" in grezza if doc.rtf else True
            if not centrata and grezza.strip() not in ("", "\\par"):
                break
            blocco.append(j)
            j -= 1
        if any(_testo(doc.righe_file[k], doc.rtf).strip().startswith("AMV") for k in blocco):
            titolo.update(blocco)
        if not doc.rtf:
            break  # nel .txt il titolo e' riconoscibile solo in testa al file
    return titolo


def scrivi_filtrato(doc: Documento, scelte: list[tuple[Asta, Riga]], titolo: bool = False) -> bytes:
    """File analogo all'originale con le sole righe scelte; le aste rimaste vuote spariscono.
    Il titolo AMV iniziale viene tolto, salvo titolo=True."""
    tieni = {r.indice for _, r in scelte}
    da_togliere = set() if titolo else _righe_titolo(doc)
    for a in doc.aste:
        if not a.righe:
            continue
        dati = [r.indice for r in a.righe]
        if not tieni.intersection(dati):
            da_togliere.update(range(a.indice, dati[0]))  # titolo e intestazione dell'asta
        # ogni blocco di righe (una x) e' seguito da una riga vuota: segue la sua sorte
        insieme = set(dati)
        blocco_tenuto = False
        for i in dati:
            if i in tieni:
                blocco_tenuto = True
            else:
                da_togliere.add(i)
            if i + 1 not in insieme:
                succ = i + 1
                if not blocco_tenuto and succ < len(doc.righe_file) and \
                        not _testo(doc.righe_file[succ], doc.rtf).strip() and \
                        "}" not in doc.righe_file[succ]:
                    da_togliere.add(succ)
                blocco_tenuto = False
    testo = "".join(r for i, r in enumerate(doc.righe_file) if i not in da_togliere)
    return testo.encode(doc.codifica)


# ------------------------------------------------------------------------- riepilogo

# chiave, indice componente, criterio
INVILUPPO = (
    ("Fx min", 0, min), ("Fx max", 0, max),
    ("Fy", 1, None), ("Fz", 2, None), ("Mx", 3, None), ("My", 4, None), ("Mz", 5, None),
)  # None = valore massimo in modulo, riportato col suo segno


def _estremo(scelte, k, criterio):
    if criterio is None:
        return max(scelte, key=lambda s: abs(s[1].valori[k]))
    return criterio(scelte, key=lambda s: s[1].valori[k])


def massimi(scelte: list[tuple[Asta, Riga]]) -> dict[str, tuple[Asta, Riga, float]]:
    """Per ogni voce di INVILUPPO: asta, riga che lo produce e valore con segno."""
    esito = {}
    for nome, k, criterio in INVILUPPO:
        a, r = _estremo(scelte, k, criterio)
        esito[nome] = (a, r, r.valori[k])
    return esito


def riepilogo(doc: Documento, scelte, per: str = "pilastro") -> list[tuple[str, str, dict]]:
    """Lista (nome, sezione, massimi) per ogni pilastro o per ogni asta."""
    gruppi: dict[int, list] = {}
    chiavi: dict[int, object] = {}
    for s in scelte:
        o = s[0].pilastro if per == "pilastro" else s[0]
        gruppi.setdefault(id(o), []).append(s)
        chiavi[id(o)] = o
    piu_gruppi = len({a.gruppo for a in doc.aste}) > 1
    esito = []
    for k, righe in gruppi.items():
        o = chiavi[k]
        prima = o.aste[0] if per == "pilastro" else o
        nome = o.nome if per == "pilastro" else str(o.numero)
        if piu_gruppi:
            nome = f"G{prima.gruppo}: {nome}"
        sezione = f"{prima.b * 100:.0f}x{prima.h * 100:.0f}" if prima.b and prima.h else ""
        esito.append((nome, sezione, massimi(righe)))
    return esito


# -------------------------------------------------------------------- riga di comando

def main():
    p = argparse.ArgumentParser(description="Filtra le sollecitazioni di un file MasterSap.")
    p.add_argument("file", type=Path)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--elenco", action="store_true", help="mostra aste e quote disponibili")
    g.add_argument("--x", type=float, nargs="+", help="ascisse locali come in tabella")
    g.add_argument("--posizione", nargs="+", choices=POSIZIONI)
    g.add_argument("--quota", type=float, nargs="+", help="quote dal piede del pilastro")
    p.add_argument("-o", "--output", type=Path)
    arg = p.parse_args()

    try:
        doc = leggi(arg.file.read_bytes())
    except (OSError, ValueError) as e:
        p.error(str(e))
    if arg.elenco:
        for pil in doc.pilastri:
            print(f"Pilastro [aste {pil.nome}]  altezza {pil.altezza:g} {doc.unita[0]}")
            for a in pil.aste:
                print(f"    asta {a.numero:<4} x = {', '.join(f'{v:g}' for v in a.ascisse)}"
                      f"   (parte da quota {a.quota_inizio:g})")
        return
    scelte = seleziona(doc, x=arg.x, posizioni=arg.posizione, quote=arg.quota)
    if not scelte:
        p.error("nessuna sezione alle quote richieste: usare --elenco per vedere quelle disponibili")

    from report import riepilogo_rtf  # qui per non caricare reportlab con --elenco
    uscita = arg.output or arg.file.with_name(f"{arg.file.stem}_filtrato{arg.file.suffix}")
    if uscita.resolve() == arg.file.resolve():
        p.error("il file di uscita coincide con l'originale")
    uscita.write_bytes(scrivi_filtrato(doc, scelte))
    tabella = uscita.with_name(f"{uscita.stem}_massimi.rtf")
    criterio = (f"x = {', '.join(f'{v:g}' for v in arg.x)} {doc.unita[0]} di ogni asta" if arg.x else
                f"quota {', '.join(f'{v:g}' for v in arg.quota)} {doc.unita[0]} dal piede" if arg.quota else
                f"posizione sull'asta: {', '.join(arg.posizione)}")
    tabella.write_bytes(riepilogo_rtf(doc, scelte, f"Sezioni: {criterio}"))
    print(f"{len(scelte)} righe, {len({id(a) for a, _ in scelte})} aste -> {uscita}\nMassimi -> {tabella}")
    if doc.non_riconosciute:
        print(f"ATTENZIONE: righe non riconosciute nel file: {doc.non_riconosciute}")


if __name__ == "__main__":
    main()
