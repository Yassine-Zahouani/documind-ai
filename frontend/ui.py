"""Système visuel de l'interface : feuille de style, composants HTML et thème des graphiques."""

from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# ---------------------------------------------------------------- jetons de design
INK = "#101828"
INK_2 = "#475467"
INK_3 = "#667085"
LINE = "#e4e7ec"
SURFACE = "#ffffff"
ACCENT = "#1d5bd8"

# Couleur fixe par type de document (palette catégorielle de référence, ordre fixe ;
# « autre » reste neutre). La couleur suit le type partout : badges, graphiques.
TYPE_META = {
    "facture": {"label": "Facture", "color": "#257de0", "icon": ":material/receipt_long:"},
    "attestation": {"label": "Attestation", "color": "#f47230", "icon": ":material/verified:"},
    "formulaire": {"label": "Formulaire", "color": "#00b894", "icon": ":material/assignment:"},
    "contrat": {"label": "Contrat", "color": "#f2a600", "icon": ":material/handshake:"},
    "autre": {"label": "Autre", "color": "#98a2b3", "icon": ":material/description:"},
}

STATUS_META = {
    "processed": ("À vérifier", "warn"),
    "validated": ("Validé", "ok"),
    "error": ("Erreur", "err"),
    "processing": ("En cours", "neutral"),
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

/* police appliquée à l'application, les icônes Material gardent leur propre police */
.stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button, .stApp li,
.stApp [data-baseweb="select"] div, .stApp summary p, .stApp h1, .stApp h2, .stApp h3 {
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
}
.material-symbols-rounded, [data-testid="stIconMaterial"] { font-family: 'Material Symbols Rounded' !important; }

/* ---- cadre général */
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1280px; }
/* en-tête opaque : sans fond, le logo se superpose au contenu quand la page défile */
header[data-testid="stHeader"] {
  background: rgba(246, 247, 249, 0.92); backdrop-filter: blur(8px);
  border-bottom: 1px solid #e4e7ec;
}
h1, h2, h3 { letter-spacing: -0.02em; color: #101828; }

/* ---- barre latérale */
section[data-testid="stSidebar"] { background: #ffffff; border-right: 1px solid #e4e7ec; }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {
  border-radius: 8px; padding: 0.45rem 0.7rem; margin: 1px 0; color: #344054;
}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover { background: #f2f4f7; }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] {
  background: #eef3fd; color: #1d5bd8; font-weight: 600;
}
.brand { display: flex; align-items: center; gap: 10px; padding: 4px 4px 14px 4px; }
.brand-mark {
  width: 34px; height: 34px; border-radius: 9px; background: #101828;
  display: grid; place-items: center;
}
.brand-name { font-weight: 700; font-size: 1.05rem; color: #101828; line-height: 1.1; }
.brand-sub { font-size: 0.75rem; color: #667085; }
.side-status { border-top: 1px solid #e4e7ec; padding-top: 12px; margin-top: 8px; font-size: 0.8rem; color: #475467; }
.side-status .row { display: flex; justify-content: space-between; align-items: center; margin: 6px 0; gap: 8px; }
.side-status code { font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; color: #475467; background: #f2f4f7;
  padding: 1px 6px; border-radius: 5px; }

/* ---- en-tête de page */
.page-head { margin-bottom: 1.6rem; }
.page-eyebrow { font-size: 0.75rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: #1d5bd8; }
.page-title { font-size: 1.9rem; font-weight: 700; letter-spacing: -0.025em; color: #101828; margin: 4px 0 6px 0; }
.page-desc { color: #667085; font-size: 0.98rem; max-width: 720px; }

/* ---- cartes */
.card { background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 18px 20px;
  box-shadow: 0 1px 2px rgba(16,24,40,.04); }
[class*="st-key-card-"] { background: #fff; border: 1px solid #e4e7ec !important; border-radius: 12px !important;
  box-shadow: 0 1px 2px rgba(16,24,40,.04); padding: 18px 20px !important; }
.section-title { font-size: 0.95rem; font-weight: 600; color: #101828; margin: 0 0 2px 0; }
.section-sub { font-size: 0.82rem; color: #667085; margin-bottom: 10px; }

/* ---- indicateurs */
.kpi { background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 16px 18px; height: 100%;
  box-shadow: 0 1px 2px rgba(16,24,40,.04); }
.kpi-label { font-size: 0.8rem; color: #667085; font-weight: 500; display: flex; align-items: center; gap: 6px; }
.kpi-value { font-size: 1.75rem; font-weight: 700; color: #101828; letter-spacing: -0.02em; margin-top: 6px; }
.kpi-hint { font-size: 0.75rem; color: #98a2b3; margin-top: 2px; }

/* ---- badges et pastilles */
.chip { display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px 2px 8px; border-radius: 999px;
  font-size: 0.78rem; font-weight: 500; background: #f2f4f7; color: #344054; border: 1px solid #e4e7ec; white-space: nowrap; }
.chip .dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.pill { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; white-space: nowrap; }
.pill.ok { background: #ecfdf3; color: #067647; }
.pill.warn { background: #fffaeb; color: #b54708; }
.pill.err { background: #fef3f2; color: #b42318; }
.pill.neutral { background: #f2f4f7; color: #475467; }
.mono { font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; color: #475467; }

/* ---- jauge de confiance */
.meter { display: flex; align-items: center; gap: 8px; }
.meter .track { flex: 1; height: 6px; background: #f2f4f7; border-radius: 999px; overflow: hidden; min-width: 60px; }
.meter .fill { height: 100%; border-radius: 999px; }
.meter .val { font-size: 0.8rem; font-weight: 600; color: #344054; min-width: 36px; text-align: right; }

/* ---- étapes du pipeline */
.steps { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 4px 0 18px 0; }
.step { background: #fff; border: 1px solid #e4e7ec; border-radius: 10px; padding: 12px 14px; }
.step .n { font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; color: #1d5bd8; font-weight: 500; }
.step .t { font-weight: 600; font-size: 0.9rem; color: #101828; margin-top: 2px; }
.step .d { font-size: 0.78rem; color: #667085; margin-top: 2px; }

/* ---- ligne de résultat */
.result-name { font-weight: 600; color: #101828; font-size: 0.92rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.result-meta { font-size: 0.78rem; color: #667085; margin-top: 2px; }

/* ---- widgets */
/* Streamlit fixe height: 4.25rem : en largeur réduite le texte replié débordait du cadre */
[data-testid="stFileUploaderDropzone"] {
  background: #fff; border: 1.5px dashed #c8d0dc; border-radius: 12px; padding: 1.4rem 1.6rem;
  height: auto !important; min-height: 4.25rem; flex-wrap: wrap; gap: .75rem 1rem;
}
[data-testid="stFileUploaderDropzone"]:hover { border-color: #1d5bd8; background: #f8faff; }
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  border-radius: 8px; font-weight: 500; border: 1px solid #d0d5dd; box-shadow: 0 1px 2px rgba(16,24,40,.05);
}
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"],
[data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] { border: 1px solid #1d5bd8; }
.stApp [data-baseweb="input"], .stApp [data-baseweb="textarea"], .stApp [data-baseweb="select"] > div {
  background: #ffffff !important; border: 1px solid #d0d5dd !important; border-radius: 8px !important;
  box-shadow: 0 1px 2px rgba(16,24,40,.04);
}
.stApp [data-baseweb="input"] input, .stApp [data-baseweb="textarea"] textarea { background: transparent !important; }
.stApp [data-baseweb="input"]:focus-within, .stApp [data-baseweb="textarea"]:focus-within,
.stApp [data-baseweb="select"] > div:focus-within { border-color: #1d5bd8 !important; box-shadow: 0 0 0 3px #e0eafc; }
[data-testid="stForm"] { border: none; padding: 0; }
[data-testid="stExpander"] details { border-radius: 10px; border-color: #e4e7ec; background: #fff; }
[data-testid="stDataFrame"] { border: 1px solid #e4e7ec; border-radius: 10px; overflow: hidden; }
.field-key { font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; color: #98a2b3; margin: -10px 0 8px 2px; }
.empty { text-align: center; padding: 48px 16px; color: #667085; }
.empty .t { font-weight: 600; color: #344054; margin-bottom: 4px; }
</style>
"""


def card(key: str):
    """Carte blanche bordée (conteneur Streamlit stylé via la classe st-key-card-*)."""
    return st.container(border=True, key=f"card-{key}")


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


# ---------------------------------------------------------------- composants
def page_header(eyebrow: str, title: str, desc: str = "") -> None:
    st.markdown(
        f'<div class="page-head"><div class="page-eyebrow">{esc(eyebrow)}</div>'
        f'<div class="page-title">{esc(title)}</div><div class="page-desc">{esc(desc)}</div></div>',
        unsafe_allow_html=True,
    )


def section(title: str, sub: str = "") -> None:
    st.markdown(
        f'<div class="section-title">{esc(title)}</div>'
        + (f'<div class="section-sub">{esc(sub)}</div>' if sub else ""),
        unsafe_allow_html=True,
    )


def type_label(t: str | None) -> str:
    return TYPE_META.get(t or "", {}).get("label", t or "—")


def type_chip(t: str | None) -> str:
    meta = TYPE_META.get(t or "", {"label": t or "—", "color": "#d0d5dd"})
    return f'<span class="chip"><span class="dot" style="background:{meta["color"]}"></span>{esc(meta["label"])}</span>'


def status_pill(s: str | None) -> str:
    label, kind = STATUS_META.get(s or "", (s or "—", "neutral"))
    return f'<span class="pill {kind}">{esc(label)}</span>'


def conf_color(c: float) -> str:
    return "#12b76a" if c >= 0.8 else "#f79009" if c >= 0.6 else "#f04438"


def meter(c: float | None) -> str:
    if c is None:
        return '<span class="mono">—</span>'
    return (
        f'<div class="meter"><div class="track"><div class="fill" style="width:{c * 100:.0f}%;'
        f'background:{conf_color(c)}"></div></div><div class="val">{c:.0%}</div></div>'
    )


def kpi(label: str, value: str, hint: str = "") -> str:
    return (
        f'<div class="kpi"><div class="kpi-label">{esc(label)}</div><div class="kpi-value">{esc(value)}</div>'
        f'<div class="kpi-hint">{esc(hint) or "&nbsp;"}</div></div>'
    )


def kpi_row(items: list[tuple[str, str, str]]) -> None:
    cols = st.columns(len(items))
    for col, (label, value, hint) in zip(cols, items):
        col.markdown(kpi(label, value, hint), unsafe_allow_html=True)


def empty_state(title: str, text: str) -> None:
    st.markdown(f'<div class="card empty"><div class="t">{esc(title)}</div>{esc(text)}</div>', unsafe_allow_html=True)


def sidebar_status(api_url: str, health: dict) -> None:
    llm = (
        f'<span class="pill ok">{esc(health.get("llm_provider", "").capitalize())} · '
        f'{esc(health.get("llm_model", "").split("/")[-1])}</span>'
        if health.get("llm_available")
        else '<span class="pill neutral">ML + règles</span>'
    )
    api = '<span class="pill ok">en ligne</span>' if health else '<span class="pill err">hors ligne</span>'
    st.markdown(
        f'<div class="side-status"><div class="row"><span>API</span>{api}</div>'
        f'<div class="row"><span>LLM</span>{llm}</div>'
        f'<div class="row"><span>Base</span><code>{esc(health.get("database", "—"))}</code></div></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- graphiques
def register_plotly_theme() -> None:
    tpl = go.layout.Template()
    tpl.layout = go.Layout(
        font=dict(family="Inter, system-ui, sans-serif", size=12, color=INK_2),
        title=dict(font=dict(size=14, color=INK), x=0, xanchor="left"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=8, r=8, t=36, b=8),
        xaxis=dict(gridcolor="#eef0f3", zeroline=False, linecolor=LINE, tickcolor=LINE),
        yaxis=dict(gridcolor="#eef0f3", zeroline=False, linecolor=LINE, tickcolor=LINE),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=LINE, font=dict(family="Inter", size=12, color=INK)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(size=12, color=INK_2)),
        colorway=[m["color"] for m in TYPE_META.values()],
    )
    pio.templates["documind"] = tpl
    pio.templates.default = "documind"
