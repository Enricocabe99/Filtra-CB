import streamlit as st
import pandas as pd
import re
import os
from collections import defaultdict
import tempfile

# Configurazione della pagina
st.set_page_config(
    page_title="Filtra Pilastri",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# CSS personalizzato per un design moderno
st.markdown("""
<style>
    .main-header {
        text-align: center;
        padding: 2rem 0;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        border-radius: 10px;
        color: white;
        margin-bottom: 2rem;
    }
    .stat-card {
        background: white;
        padding: 1.5rem;
        border-radius: 10px;
        box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        text-align: center;
        margin: 0.5rem 0;
    }
    .stat-number {
        font-size: 2.5rem;
        font-weight: bold;
        color: #667eea;
    }
    .stat-label {
        color: #666;
        font-size: 0.9rem;
        margin-top: 0.5rem;
    }
    .section-title {
        color: #333;
        border-bottom: 2px solid #667eea;
        padding-bottom: 0.5rem;
        margin: 2rem 0 1rem 0;
    }
</style>
""", unsafe_allow_html=True)

def extract_nc_from_field(field):
    try:
        return int(field)
    except ValueError:
        pass
    numbers = re.findall(r'\d+', field)
    if numbers:
        return int(numbers[0])
    return None

def process_file_content(content):
    """Processa il contenuto del file"""
    lines = content.split('\n')
    
    GLOBAL_MAX = {
        'my': {'value': 0, 'asta': None, 'nc': None},
        'mz': {'value': 0, 'asta': None, 'nc': None},
        'fx': {'value': 0, 'asta': None, 'nc': None},
        'fy': {'value': 0, 'asta': None, 'nc': None},
        'fz': {'value': 0, 'asta': None, 'nc': None}
    }
    
    output_lines = []
    current_asta = None
    in_table = False
    filtered_count = 0
    total_lines = 0
    removed_lines = 0
    asta_stats = defaultdict(lambda: {
        'max_fx': 0, 'min_fx': 0, 
        'max_fy': 0, 'max_fz': 0,
        'max_my': 0, 'max_mz': 0,
        'line_count': 0
    })
    
    asta_pattern = re.compile(r'^ASTA NUM\.\s+(\d+)')
    
    i = 0
    while i < len(lines):
        line = lines[i]
        total_lines += 1
        
        asta_match = asta_pattern.match(line)
        if asta_match:
            if current_asta is not None and output_lines:
                pass
            current_asta = int(asta_match.group(1))
            in_table = False
            output_lines.append(line.rstrip())
            i += 1
            continue
        
        if current_asta is not None:
            if '--------' in line and '-------' in line:
                output_lines.append(line.rstrip())
                in_table = True
                i += 1
                continue
            
            if in_table and ('NC' in line and 'x' in line and 'Fx' in line):
                output_lines.append(line.rstrip())
                i += 1
                continue
            
            if in_table:
                parts = line.split()
                if len(parts) >= 2:
                    nc = extract_nc_from_field(parts[0])
                    
                    if nc is not None:
                        try:
                            x_val = float(parts[1])
                            
                            if x_val == 0:
                                output_lines.append(line.rstrip())
                                filtered_count += 1
                                asta_stats[current_asta]['line_count'] += 1
                                
                                if len(parts) >= 8:
                                    try:
                                        fx = float(parts[2])
                                        fy = float(parts[3])
                                        fz = float(parts[4])
                                        my = float(parts[6])
                                        mz = float(parts[7])
                                        
                                        stats = asta_stats[current_asta]
                                        stats['max_fx'] = max(stats['max_fx'], abs(fx))
                                        stats['min_fx'] = min(stats['min_fx'], fx)
                                        stats['max_fy'] = max(stats['max_fy'], abs(fy))
                                        stats['max_fz'] = max(stats['max_fz'], abs(fz))
                                        stats['max_my'] = max(stats['max_my'], abs(my))
                                        stats['max_mz'] = max(stats['max_mz'], abs(mz))
                                        
                                        for key, val in [('my', abs(my)), ('mz', abs(mz)),
                                                         ('fx', abs(fx)), ('fy', abs(fy)),
                                                         ('fz', abs(fz))]:
                                            if val > GLOBAL_MAX[key]['value']:
                                                GLOBAL_MAX[key]['value'] = val
                                                GLOBAL_MAX[key]['asta'] = current_asta
                                                GLOBAL_MAX[key]['nc'] = nc
                                    except (ValueError, IndexError):
                                        pass
                            else:
                                removed_lines += 1
                        except (ValueError, IndexError):
                            if line.strip() == '':
                                output_lines.append(line.rstrip())
                            elif not any(c.isdigit() for c in line):
                                output_lines.append(line.rstrip())
                    else:
                        if line.strip() == '':
                            output_lines.append(line.rstrip())
                        elif not any(c.isdigit() for c in line):
                            output_lines.append(line.rstrip())
                else:
                    if line.strip() == '':
                        output_lines.append(line.rstrip())
                    elif not any(c.isdigit() for c in line):
                        output_lines.append(line.rstrip())
                
                i += 1
                continue
            
            if '--------' in line:
                output_lines.append(line.rstrip())
                i += 1
                continue
            if 'NC' in line and 'x' in line:
                output_lines.append(line.rstrip())
                i += 1
                continue
        
        output_lines.append(line.rstrip())
        i += 1
    
    return {
        'total_lines': total_lines,
        'filtered_count': filtered_count,
        'removed_lines': removed_lines,
        'asta_count': len(asta_stats),
        'asta_stats': dict(asta_stats),
        'global_max': GLOBAL_MAX,
        'output_text': '\n'.join(output_lines)
    }

# Interfaccia Streamlit
st.markdown('<div class="main-header"><h1>🏗️ Filtra Pilastri</h1><p>Analisi e filtraggio sezioni a quota zero</p></div>', unsafe_allow_html=True)

# Sidebar
with st.sidebar:
    st.markdown("### 📤 Carica file")
    uploaded_file = st.file_uploader("Seleziona un file di testo", type=['txt'])
    
    st.markdown("---")
    st.markdown("### ℹ️ Informazioni")
    st.markdown("""
    **Come funziona:**
    1. Carica un file di testo con i dati strutturali
    2. L'app filtrerà automaticamente le sezioni a quota zero (x=0)
    3. Visualizza i risultati e scarica il file filtrato
    
    **Formato supportato:**
    File di output di software strutturali (SAP2000, MIDAS, etc.)
    """)

# Main content
if uploaded_file is not None:
    # Leggi il file
    content = uploaded_file.getvalue().decode('utf-8')
    
    # Processa il file
    with st.spinner('Elaborazione in corso...'):
        result = process_file_content(content)
    
    # Mostra statistiche in card
    st.markdown("### 📊 Statistiche Elaborazione")
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.markdown(f"""
        <div class="stat-card">
            <div class="stat-number">{result['total_lines']}</div>
            <div class="stat-label">Righe Totali</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        st.markdown(f"""
        <div class="stat-card">
            <div class="stat-number" style="color: #22c55e;">{result['filtered_count']}</div>
            <div class="stat-label">Righe Mantenute (x=0)</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        st.markdown(f"""
        <div class="stat-card">
            <div class="stat-number" style="color: #ef4444;">{result['removed_lines']}</div>
            <div class="stat-label">Righe Rimosse (x≠0)</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col4:
        st.markdown(f"""
        <div class="stat-card">
            <div class="stat-number">{result['asta_count']}</div>
            <div class="stat-label">Aste Elaborate</div>
        </div>
        """, unsafe_allow_html=True)
    
    # Tabs per i risultati
    tab1, tab2, tab3 = st.tabs(["📋 Report Aste", "🏆 Massimi Globali", "📄 File Filtrato"])
    
    with tab1:
        st.markdown("### 📋 Statistiche per Asta")
        
        # Crea DataFrame per le statistiche
        data = []
        for asta in sorted(result['asta_stats'].keys()):
            stats = result['asta_stats'][asta]
            if stats['line_count'] > 0:
                data.append({
                    'Asta': asta,
                    'Linee': stats['line_count'],
                    '|Fx|max (kN)': f"{stats['max_fx']:.2f}",
                    '|Fy|max (kN)': f"{stats['max_fy']:.2f}",
                    '|Fz|max (kN)': f"{stats['max_fz']:.2f}",
                    '|My|max (kN*m)': f"{stats['max_my']:.2f}",
                    '|Mz|max (kN*m)': f"{stats['max_mz']:.2f}"
                })
        
        if data:
            df = pd.DataFrame(data)
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.warning("Nessun dato disponibile")
    
    with tab2:
        st.markdown("### 🏆 Aste Più Sollecitate")
        
        gm = result['global_max']
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.info(f"**|My| massimo:** {gm['my']['value']:.2f} kN*m  \n(Asta {gm['my']['asta']}, NC {gm['my']['nc']})")
            st.info(f"**|Mz| massimo:** {gm['mz']['value']:.2f} kN*m  \n(Asta {gm['mz']['asta']}, NC {gm['mz']['nc']})")
        
        with col2:
            st.info(f"**|Fx| massimo:** {gm['fx']['value']:.2f} kN  \n(Asta {gm['fx']['asta']}, NC {gm['fx']['nc']})")
            st.info(f"**|Fy| massimo:** {gm['fy']['value']:.2f} kN  \n(Asta {gm['fy']['asta']}, NC {gm['fy']['nc']})")
            st.info(f"**|Fz| massimo:** {gm['fz']['value']:.2f} kN  \n(Asta {gm['fz']['asta']}, NC {gm['fz']['nc']})")
    
    with tab3:
        st.markdown("### 📄 File Filtrato")
        st.text_area("Contenuto del file filtrato (x=0)", 
                    result['output_text'], 
                    height=400)
        
        # Download del file filtrato
        st.download_button(
            label="📥 Scarica file filtrato",
            data=result['output_text'],
            file_name=uploaded_file.name.replace('.txt', '_filtrato.txt'),
            mime='text/plain'
        )
        
else:
    # Messaggio quando non c'è file
    st.markdown("""
    <div style="text-align: center; padding: 4rem 0;">
        <div style="font-size: 4rem; margin-bottom: 1rem;">📂</div>
        <h3 style="color: #666;">Carica un file per iniziare</h3>
        <p style="color: #999;">Utilizza il pannello laterale per selezionare il file di input</p>
    </div>
    """, unsafe_allow_html=True)