from pathlib import Path

import pandas as pd
import streamlit as st

import filtro
import modello
import report

st.set_page_config(page_title="Filtra Pilastri", page_icon="🏗️", layout="wide")

st.title("🏗️ Filtra Pilastri")
st.caption("Filtro delle sollecitazioni MasterSap alle quote scelte e tabella dei massimi")


@st.cache_data(show_spinner="Lettura del file...")
def prepara(dati: bytes):
    return filtro.leggi(dati)


@st.cache_data(show_spinner="Lettura del modello SAF...")
def prepara_saf(dati: bytes):
    return modello.leggi_saf(dati)


CRITERI = {
    "quota": "Quota dal piede del pilastro",  # la prima voce e' quella selezionata all'apertura
    "x": "x della tabella",
    "posizione": "Posizione sull'asta",
    "tutte": "Tutte le sezioni",
}
AIUTO = {
    "x": "Ascissa locale scritta nel file. Riparte da 0 su ogni asta: se un pilastro è diviso in più aste, "
         "x = 0 comprende anche sezioni intermedie.",
    "quota": "Le aste consecutive (NF di una = NI della successiva) sono sommate in un unico pilastro: "
             "quota 0 è solo la base.",
    "posizione": "Inizio, sezioni intermedie o fine di ogni asta, qualunque sia la sua lunghezza.",
    "tutte": "Nessun filtro: utile per i massimi lungo tutto il pilastro.",
}

with st.sidebar:
    st.header("1. File")
    caricato = st.file_uploader("File esportato da MasterSap", type=["rtf", "txt"], key="file")
    caricato_saf = st.file_uploader("Modello SAF (facoltativo)", type=["xlsx"], key="saf",
                                    help="Esportazione SAF di MasterSap: serve solo a mostrare la struttura e a "
                                         "controllare che sia quella giusta.")

if caricato is None:
    st.info("Carica dal pannello laterale il file .rtf (o .txt) delle sollecitazioni.")
    st.stop()

try:
    doc = prepara(caricato.getvalue())
except (ValueError, UnicodeError) as e:
    st.error(str(e))
    st.stop()

lung = doc.unita[0]
with st.sidebar:
    st.header("2. Quote")
    criterio = st.radio("Scegli le sezioni per", list(CRITERI), format_func=CRITERI.get, key="criterio")
    st.caption(AIUTO[criterio])
    parametri, descrizione = {}, "Tutte le sezioni"
    if criterio == "x":
        v = st.multiselect(f"x ({lung})", doc.ascisse(), default=doc.ascisse()[:1],
                           format_func=lambda q: f"{q:g}", key="x")
        parametri, descrizione = {"x": v}, f"Sezioni a x = {', '.join(f'{q:g}' for q in sorted(v))} {lung} di ogni asta"
    elif criterio == "quota":
        v = st.multiselect(f"Quota ({lung})", doc.quote(), default=doc.quote()[:1],
                           format_func=lambda q: f"{q:g}", key="quota")
        parametri, descrizione = {"quote": v}, f"Sezioni a quota {', '.join(f'{q:g}' for q in sorted(v))} {lung} dal piede del pilastro"
    elif criterio == "posizione":
        v = st.multiselect("Posizione", filtro.POSIZIONI, default=["inizio"], key="posizione")
        parametri, descrizione = {"posizioni": v}, f"Sezioni di {', '.join(v)} asta"

    st.header("3. Pilastri")
    nomi = st.multiselect("Solo questi (vuoto = tutti)", range(len(doc.pilastri)),
                          format_func=lambda i: f"Aste {doc.pilastri[i].nome}", key="pilastri")
    aste = [a for i in nomi for a in doc.pilastri[i].aste] if nomi else None

scelte = filtro.seleziona(doc, aste=aste, **parametri)
if doc.non_riconosciute:
    st.error(f"{len(doc.non_riconosciute)} righe del file sembrano dati ma non sono state lette "
             f"(righe {', '.join(map(str, doc.non_riconosciute[:10]))}): controllare il file originale.")
if not scelte:
    st.warning("Nessuna sezione alle quote scelte.")
    st.stop()

tenute = list({id(a): a for a, _ in scelte}.values())
considerate = aste or doc.aste
c = st.columns(4)
c[0].metric("Pilastri", len({id(a.pilastro) for a in tenute}))
c[1].metric("Aste tenute", f"{len(tenute)} di {len(considerate)}")
c[2].metric("Righe tenute", len(scelte))
c[3].metric("Righe totali", sum(len(a.righe) for a in doc.aste))

if criterio == "x":
    non_base = [a.numero for a, r in {(a, r.x): (a, r) for a, r in scelte}.values()
                if r.x == 0 and a.quota_inizio > 0]
    if non_base:
        st.warning(f"A x = 0 ci sono anche {len(non_base)} aste che non partono dalla base del pilastro "
                   f"({', '.join(map(str, non_base))}). Per avere solo la base usa «{CRITERI['quota']}» = 0.")
saltati = [p.nome for p in doc.pilastri
           if (not nomi or p in [doc.pilastri[i] for i in nomi]) and not any(a.pilastro is p for a in tenute)]
if saltati:
    st.warning(f"{len(saltati)} pilastri non hanno sezioni a queste quote e non compaiono nel file: "
               f"aste {'; '.join(saltati)}.")

# ------------------------------------------------------------------ modello (facoltativo)


def mostra_modello(dati_saf: bytes):
    st.subheader("Modello")
    try:
        saf = prepara_saf(dati_saf)
    except ValueError as e:
        st.warning(f"{e} La struttura non viene mostrata; il filtro funziona lo stesso.")
        return
    cfr = modello.confronta(doc, saf)
    totale = sum(bool(a.righe) for a in doc.aste)
    if not cfr.problemi:
        st.success(f"Il modello corrisponde: {totale} aste su {totale} hanno stesso numero, nodi, "
                   "lunghezza e sezione nei due file.")
    else:
        st.error(f"Controlla i file: {len(cfr.problemi)} aste su {totale} non corrispondono al modello SAF.")
        with st.expander("Aste che non corrispondono"):
            st.dataframe(pd.DataFrame([{"Asta": a.numero, "Differenza": m} for a, m in cfr.problemi]),
                         width="stretch", hide_index=True)
    if cfr.mancanti:
        st.info(f"{len(cfr.mancanti)} pilastri degli stessi gruppi sono nel modello ma non nel file delle "
                f"sollecitazioni: aste {', '.join(str(s.numero) for s in cfr.mancanti)}.")
    if cfr.capovolte:
        st.warning("Queste aste vanno dall'alto verso il basso, quindi le quote dal piede non sono valide: "
                   f"{', '.join(str(a.numero) for a in cfr.capovolte)}.")
    if not cfr.trovate:
        return

    k = st.columns([1, 1, 1.2])
    vista = k[0].radio("Vista", ["Pianta", "3D"], horizontal=True, key="vista")
    contesto = k[1].checkbox("Mostra travi e tegoli", value=True, key="contesto")
    evidenziati = [doc.pilastri[i] for i in nomi] if nomi else None
    if vista == "Pianta":
        fig = modello.figura_pianta(doc, saf, cfr, evidenziati, contesto)
        nota = "Numeri delle aste di ogni pilastro, dal basso verso l'alto."
    else:
        numeri = k[2].radio("Numeri", ["per pilastro", "per singola asta"], horizontal=True, key="numeri")
        fig = modello.figura_3d(doc, saf, cfr, scelte, evidenziati, contesto, numeri == "per singola asta")
        nota = "In arancio le sezioni tenute dal filtro. Le altezze sono amplificate per leggere meglio i numeri."
    st.plotly_chart(fig, width="stretch", key=f"figura_{vista}")
    st.caption(nota + " Passa sopra un pilastro per vedere nodi e lunghezze. In rosso le aste che non corrispondono.")


if caricato_saf is not None:
    mostra_modello(caricato_saf.getvalue())

st.subheader("File filtrato")
nome = Path(caricato.name)
filtrato = filtro.scrivi_filtrato(doc, scelte)
st.download_button(f"📥 Scarica {nome.stem}_filtrato{nome.suffix}", filtrato,
                   f"{nome.stem}_filtrato{nome.suffix}",
                   "application/rtf" if doc.rtf else "text/plain", type="primary")

st.subheader("Sollecitazioni massime")
per = st.radio("Una riga per", ["pilastro", "asta"], horizontal=True, key="per")
decimali = st.column_config.NumberColumn(format="%.2f")


def mostra(righe):
    df = pd.DataFrame(righe)
    st.dataframe(df, width="stretch", hide_index=True,
                 column_config={k: decimali for k in df if k[:2] in filtro.COMPONENTI})


t1, t2, t3 = st.tabs(["Massimi", "Con sollecitazioni concomitanti", "Massimi assoluti"])
with t1:
    mostra(report.righe_massimi(doc, scelte, per))
    st.caption(report.NOTA)
with t2:
    mostra(report.righe_concomitanti(doc, scelte, per))
    st.caption("Ogni riga è una combinazione reale: le sei sollecitazioni agiscono insieme.")
with t3:
    mostra(report.righe_concomitanti(doc, scelte, "tutti"))

st.markdown("**Scarica la tabella dei massimi**")
base = f"{nome.stem}_massimi"
b = st.columns(4)
b[0].download_button("RTF", report.riepilogo_rtf(doc, scelte, descrizione, per), f"{base}.rtf",
                     "application/rtf", width="stretch")
b[1].download_button("PDF", report.riepilogo_pdf(doc, scelte, descrizione, per), f"{base}.pdf",
                     "application/pdf", width="stretch")
b[2].download_button("Excel", report.riepilogo_xlsx(doc, scelte, descrizione, per), f"{base}.xlsx",
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
b[3].download_button("TXT", report.riepilogo_txt(doc, scelte, per), f"{base}.txt",
                     "text/plain", width="stretch")
