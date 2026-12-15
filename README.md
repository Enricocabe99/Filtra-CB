# Filtra Pilastri

Filtra le sollecitazioni dei pilastri esportate da MasterSap alle quote scelte e crea la tabella dei massimi.

## Avvio
```
pip install -r requirements.txt
streamlit run app.py
```
1. Carica il file `.rtf` esportato da MasterSap (va bene anche `.txt`). Non risalvarlo con Word.
   Se vuoi, carica anche il modello **SAF** (`.xlsx`): l'app mostra i pilastri in pianta e in 3D con i numeri
   originali delle aste e controlla che i due file siano dello stesso modello. Senza SAF il resto funziona uguale.
2. Scegli le quote, una o più:
   - **Quota dal piede del pilastro** (predefinita): somma le aste consecutive (NF di una = NI della successiva)
   - **x della tabella**: ascissa locale dell'asta, riparte da 0 su ogni asta
   - **Posizione sull'asta**: inizio, intermedia, fine
   - **Tutte le sezioni**
3. Scarica il file filtrato, uguale all'originale ma senza il titolo AMV e con le sole sezioni scelte, e la tabella dei
   massimi (Fx, Fy, Fz, Mx, My, Mz) in RTF, PDF, Excel o TXT.

Le quote dal piede presuppongono che ogni asta vada dal basso (NI) verso l'alto (NF).

## Da riga di comando
```
python filtro.py Carichi.rtf --elenco
python filtro.py Carichi.rtf --x 0 345
python filtro.py Carichi.rtf --quota 0
python filtro.py Carichi.rtf --posizione fine
```

## File
- `filtro.py`: lettura, filtro e massimi (senza dipendenze esterne)
- `report.py`: tabelle RTF, PDF, Excel, TXT
- `modello.py`: lettura del SAF, confronto con le sollecitazioni e figure
- `app.py`: interfaccia Streamlit
- `test_filtro.py`: prove automatiche (`pytest`)
