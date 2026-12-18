"""Interface Streamlit de DocuMind AI."""

import json
import os
import sys
from io import StringIO

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # module ui voisin, quel que soit le lanceur
import ui  # noqa: E402

API = os.getenv("API_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(
    page_title="DocuMind AI", page_icon=":material/description:", layout="wide", initial_sidebar_state="expanded"
)
ui.inject_css()
st.logo(os.path.join(os.path.dirname(__file__), "assets", "logo.svg"), size="large")
ui.register_plotly_theme()


# ------------------------------------------------------------------ accès API
def api(method: str, path: str, **kw):
    try:
        r = requests.request(method, f"{API}{path}", timeout=300, **kw)
    except requests.ConnectionError:
        st.error(
            f"L'API est injoignable ({API}). Lancez le backend : `uvicorn backend.app.main:app`",
            icon=":material/cloud_off:",
        )
        st.stop()
    if r.status_code >= 400:
        st.error(f"Erreur {r.status_code} : {r.text[:300]}", icon=":material/error:")
        return None
    return r


@st.cache_data(ttl=60, show_spinner=False)
def categories():
    r = api("GET", "/api/categories")
    return r.json() if r else {}


@st.cache_data(ttl=15, show_spinner=False)
def health():
    try:
        return requests.get(f"{API}/api/health", timeout=5).json()
    except requests.RequestException:
        return {}


def open_document(doc_id: int):
    st.session_state.doc_id = doc_id
    st.switch_page(PAGE_REVIEW)


# ------------------------------------------------------------------ 1. import
def page_import():
    ui.page_header(
        "Traitement",
        "Importer des documents",
        "Déposez des PDF (natifs ou scannés), des images ou du texte : chaque fichier est lu, "
        "classé puis analysé automatiquement.",
    )
    st.markdown(
        """
    <div class="steps">
      <div class="step"><div class="n">01</div><div class="t">Lecture</div><div class="d">Texte natif du PDF ou OCR Tesseract</div></div>
      <div class="step"><div class="n">02</div><div class="t">Classification</div><div class="d">Facture, attestation, formulaire, contrat…</div></div>
      <div class="step"><div class="n">03</div><div class="t">Extraction</div><div class="d">Champs propres à chaque type de document</div></div>
      <div class="step"><div class="n">04</div><div class="t">Vérification</div><div class="d">Contrôle, correction et validation</div></div>
    </div>""",
        unsafe_allow_html=True,
    )

    h = health()
    with ui.card("c1"):
        files = st.file_uploader(
            "Fichiers",
            accept_multiple_files=True,
            label_visibility="collapsed",
            type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp", "txt"],
        )
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        use_llm = c1.toggle(
            f"Analyse assistée par LLM ({h.get('llm_provider', 'LLM').capitalize()})",
            value=h.get("llm_available", False),
            disabled=not h.get("llm_available"),
            help="Classification des cas incertains et extraction par le LLM. " "Sans clé API : modèle ML + règles.",
        )
        run = c2.button(
            f"Analyser {len(files)} fichier{'s' if len(files) > 1 else ''}" if files else "Analyser",
            type="primary",
            icon=":material/bolt:",
            disabled=not files,
            use_container_width=True,
        )

    if run:
        results, bar = [], st.progress(0.0, text="Analyse en cours…")
        for i, f in enumerate(files):
            bar.progress(i / len(files), text=f"Analyse de {f.name} ({i + 1}/{len(files)})")
            r = api(
                "POST",
                "/api/documents/upload",
                params={"use_llm": use_llm},
                files=[("files", (f.name, f.getvalue(), f.type or "application/octet-stream"))],
            )
            if r:
                results.extend(r.json())
        bar.empty()
        st.session_state.last_results = results
        st.toast(f"{len(results)} document(s) analysé(s)", icon=":material/check_circle:")

    results = st.session_state.get("last_results")
    if results:
        st.write("")
        ui.section("Résultats de l'analyse", "Ouvrez un document pour vérifier et valider les informations extraites.")
        for d in results:
            with ui.card(f"res{d['id']}"):
                c = st.columns([4, 2, 2, 1.4, 1.3], vertical_alignment="center")
                c[0].markdown(
                    f'<div class="result-name">{ui.esc(d["filename"])}</div>'
                    f'<div class="result-meta">{ui.esc(d["ocr_method"] or "—")} · '
                    f'{d["processing_ms"] or 0} ms · {d["page_count"]} page(s)</div>',
                    unsafe_allow_html=True,
                )
                c[1].markdown(ui.type_chip(d["doc_type"]), unsafe_allow_html=True)
                c[2].markdown(ui.meter(d["type_confidence"]), unsafe_allow_html=True)
                c[3].markdown(ui.status_pill(d["status"]), unsafe_allow_html=True)
                if c[4].button(
                    "Ouvrir", key=f"open_{d['id']}", icon=":material/arrow_forward:", use_container_width=True
                ):
                    open_document(d["id"])
                if d["status"] == "error":
                    st.caption(f":red[{d['error_message']}]")


# ------------------------------------------------------------------ 2. vérification
def _field_input(key, label, value, doc_id, help_text):
    k = f"f_{doc_id}_{key}"
    if isinstance(value, list):
        txt = st.text_area(label, value="\n".join(map(str, value)), key=k, help=help_text, height=90)
        return [v for v in txt.splitlines() if v.strip()]
    if isinstance(value, (int, float)) and not isinstance(value, bool) or "montant" in key:
        txt = st.text_input(label, value="" if value is None else str(value), key=k, help=help_text)
        try:
            return float(txt.replace(",", ".").replace(" ", "")) if txt.strip() else None
        except ValueError:
            st.warning(f"« {txt} » n'est pas un nombre")
            return txt
    txt = st.text_input(label, value="" if value is None else str(value), key=k, help=help_text)
    return txt.strip() or None


def page_review():
    ui.page_header(
        "Traitement",
        "Vérification et correction",
        "Comparez le document original aux informations extraites, corrigez si besoin puis validez.",
    )
    r = api("GET", "/api/documents", params={"limit": 500})
    docs = r.json() if r else []
    if not docs:
        ui.empty_state("Aucun document", "Importez des documents pour commencer la vérification.")
        return
    ids = [d["id"] for d in docs]
    labels = {
        d["id"]: f"#{d['id']}  ·  {d['filename']}  ·  {ui.STATUS_META.get(d['status'], (d['status'],))[0]}"
        for d in docs
    }
    default = st.session_state.get("doc_id", ids[0])
    doc_id = st.selectbox(
        "Document",
        ids,
        index=ids.index(default) if default in ids else 0,
        format_func=labels.get,
        label_visibility="collapsed",
    )
    st.session_state.doc_id = doc_id
    doc = api("GET", f"/api/documents/{doc_id}").json()
    cats = categories()

    st.write("")
    c = st.columns(4)
    c[0].markdown(
        ui.kpi("Type détecté", ui.type_label(doc["doc_type"]), f"méthode : {doc['classifier_method'] or '—'}"),
        unsafe_allow_html=True,
    )
    conf = doc["type_confidence"]
    c[1].markdown(
        f'<div class="kpi"><div class="kpi-label">Confiance</div><div style="margin-top:14px">'
        f'{ui.meter(conf)}</div><div class="kpi-hint">seuil de revue : 60 %</div></div>',
        unsafe_allow_html=True,
    )
    ocr_hint = f"confiance OCR {doc['ocr_confidence']:.0%}" if doc["ocr_confidence"] is not None else ""
    c[2].markdown(
        ui.kpi(
            "Lecture",
            {"pdf_text": "PDF natif", "tesseract": "OCR", "plain_text": "Texte"}.get(
                doc["ocr_method"], doc["ocr_method"] or "—"
            ),
            ocr_hint,
        ),
        unsafe_allow_html=True,
    )
    c[3].markdown(
        ui.kpi(
            "Extraction",
            {"rules": "Règles", "hybrid": "Règles + LLM", "llm": "LLM"}.get(
                doc["extraction_method"], doc["extraction_method"] or "—"
            ),
            f"{doc['processing_ms'] or 0} ms",
        ),
        unsafe_allow_html=True,
    )
    if doc["status"] == "error":
        st.error(doc["error_message"], icon=":material/error:")

    st.write("")
    left, right = st.columns([1, 1], gap="large")
    with left:
        with ui.card("c3"):
            ui.section("Document original", ui.esc(doc["filename"]))
            f = api("GET", f"/api/documents/{doc_id}/file")
            if f is not None:
                if doc["mime_type"].startswith("image/"):
                    st.image(f.content, use_container_width=True)
                else:
                    st.download_button(
                        "Télécharger l'original", f.content, file_name=doc["filename"], icon=":material/download:"
                    )
            with st.expander(
                "Texte extrait", icon=":material/notes:", expanded=not doc["mime_type"].startswith("image/")
            ):
                st.code(doc["raw_text"] or "", language=None, wrap_lines=True, height=420)

    with right:
        with ui.card("c4"):
            head, pill = st.columns([3, 1], vertical_alignment="center")
            with head:
                ui.section("Informations extraites", "Les champs modifiés sont marqués « modifié ».")
            pill.markdown(
                f'<div style="text-align:right">{ui.status_pill(doc["status"])}</div>', unsafe_allow_html=True
            )
            types = list(cats)
            t1, t2 = st.columns([3, 1.3], vertical_alignment="bottom")
            new_type = t1.selectbox(
                "Type de document",
                types,
                index=types.index(doc["doc_type"]) if doc["doc_type"] in types else len(types) - 1,
                format_func=ui.type_label,
                key=f"type_{doc_id}",
            )
            if t2.button(
                "Changer", disabled=new_type == doc["doc_type"], use_container_width=True, icon=":material/swap_horiz:"
            ):
                api("PUT", f"/api/documents/{doc_id}", json={"doc_type": new_type})
                st.rerun()

            fields = cats.get(doc["doc_type"], {}).get("fields", {})
            data = doc["final_data"]
            with st.form(f"form_{doc_id}", border=False):
                new = {}
                items = list(fields.items())
                for row in range(0, len(items), 2):  # une rangée par paire : les champs restent alignés
                    grid = st.columns(2)
                    for col, (key, desc) in zip(grid, items[row : row + 2]):
                        original = (doc["extracted_data"] or {}).get(key)
                        label = desc.split(" (")[0]
                        if data.get(key) != original:
                            label += "  · modifié"
                        with col:
                            new[key] = _field_input(key, label, data.get(key), doc_id, f"{desc} — champ `{key}`")
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Enregistrer", icon=":material/save:", use_container_width=True)
                validate = b2.form_submit_button(
                    "Valider le document", type="primary", icon=":material/task_alt:", use_container_width=True
                )
            if save or validate:
                if api("PUT", f"/api/documents/{doc_id}", json={"data": new, "validate_document": validate}):
                    st.toast(
                        "Document validé" if validate else "Corrections enregistrées", icon=":material/check_circle:"
                    )
                    st.rerun()

        if doc["corrections"]:
            with st.expander(f"Historique des corrections ({len(doc['corrections'])})", icon=":material/history:"):
                df = pd.DataFrame(doc["corrections"])[["field_name", "old_value", "new_value", "created_at"]]
                df.columns = ["Champ", "Ancienne valeur", "Nouvelle valeur", "Date"]
                st.dataframe(df, hide_index=True, use_container_width=True)
        a1, a2, _ = st.columns([1, 1, 1.4])
        if a1.button("Ré-analyser", icon=":material/refresh:", use_container_width=True):
            api("POST", f"/api/documents/{doc_id}/reprocess")
            st.rerun()
        if a2.button("Supprimer", icon=":material/delete:", use_container_width=True):
            api("DELETE", f"/api/documents/{doc_id}")
            st.session_state.pop("doc_id", None)
            st.rerun()


# ------------------------------------------------------------------ 3. historique
def page_history():
    ui.page_header(
        "Données", "Historique des traitements", "Tous les documents analysés. Sélectionnez une ligne pour l'ouvrir."
    )
    cats = categories()
    with ui.card("c5"):
        c1, c2, c3 = st.columns([1.2, 1.2, 2.6])
        t = c1.selectbox(
            "Type",
            ["(tous)"] + list(cats),
            format_func=lambda x: "Tous les types" if x == "(tous)" else ui.type_label(x),
        )
        s = c2.selectbox(
            "Statut",
            ["(tous)"] + list(ui.STATUS_META),
            format_func=lambda x: "Tous les statuts" if x == "(tous)" else ui.STATUS_META[x][0],
        )
        q = c3.text_input("Recherche", placeholder="Nom de fichier ou contenu du document…")
    params = {"limit": 1000}
    if t != "(tous)":
        params["doc_type"] = t
    if s != "(tous)":
        params["status"] = s
    if q:
        params["q"] = q
    r = api("GET", "/api/documents", params=params)
    docs = r.json() if r else []
    if not docs:
        ui.empty_state("Aucun résultat", "Aucun document ne correspond à ces filtres.")
        return
    df = pd.DataFrame(docs)
    view = pd.DataFrame(
        {
            "ID": df["id"],
            "Fichier": df["filename"],
            "Type": df["doc_type"].map(ui.type_label),
            "Confiance": df["type_confidence"],
            "Statut": df["status"].map(lambda x: ui.STATUS_META.get(x, (x,))[0]),
            "Extraction": df["extraction_method"].map({"rules": "Règles", "hybrid": "Règles + LLM"}).fillna("—"),
            "Durée (ms)": df["processing_ms"],
            "Date": pd.to_datetime(df["created_at"]),
        }
    )
    st.caption(f"{len(view)} document(s)")
    sel = st.dataframe(
        view,
        hide_index=True,
        use_container_width=True,
        on_select="rerun",
        selection_mode="single-row",
        height=min(560, 38 + 35 * len(view)),
        column_config={
            "ID": st.column_config.NumberColumn(width="small"),
            "Confiance": st.column_config.ProgressColumn(min_value=0, max_value=1, format="percent"),
            "Date": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm"),
        },
    )
    if sel.selection.rows:
        open_document(int(view.iloc[sel.selection.rows[0]]["ID"]))


# ------------------------------------------------------------------ 4. export
def page_export():
    ui.page_header(
        "Données",
        "Exporter les résultats",
        "Téléchargez les données extraites (corrections incluses) pour les exploiter dans un tableur "
        "ou un autre système.",
    )
    cats = categories()
    left, right = st.columns([1, 2.2], gap="large")
    with left:
        with ui.card("c6"):
            ui.section("Paramètres")
            t = st.selectbox(
                "Type de document",
                ["(tous)"] + list(cats),
                format_func=lambda x: "Tous les types" if x == "(tous)" else ui.type_label(x),
            )
            s = st.selectbox(
                "Statut",
                ["(tous)", "validated", "processed"],
                format_func=lambda x: "Tous" if x == "(tous)" else ui.STATUS_META[x][0],
            )
            fmt = st.segmented_control("Format", ["csv", "json"], default="csv", format_func=str.upper) or "csv"
            params = {"fmt": fmt}
            if t != "(tous)":
                params["doc_type"] = t
            if s != "(tous)":
                params["status"] = s
            r = api("GET", "/api/export", params=params)
            if r is None:
                return
            st.download_button(
                f"Télécharger le {fmt.upper()}",
                r.content,
                file_name=f"documind_export.{fmt}",
                mime="text/csv" if fmt == "csv" else "application/json",
                type="primary",
                icon=":material/download:",
                use_container_width=True,
            )
            st.caption("Astuce : exportez un seul type de document pour obtenir des colonnes homogènes.")
    with right:
        with ui.card("c7"):
            ui.section("Aperçu", "Premières lignes de l'export")
            if fmt == "json":
                data = json.loads(r.content)
                st.json(data[:5]) if data else st.caption("Export vide.")
            else:
                text = r.content.decode("utf-8-sig")
                df = pd.read_csv(StringIO(text)) if text.strip() else pd.DataFrame()
                if df.empty:
                    st.caption("Export vide.")
                else:
                    st.dataframe(df.dropna(axis=1, how="all"), hide_index=True, use_container_width=True)


# ------------------------------------------------------------------ 5. tableau de bord
def page_dashboard():
    ui.page_header(
        "Pilotage",
        "Tableau de bord",
        "Volumes traités, qualité de la classification et de l'extraction, mesurée à partir des "
        "corrections des utilisateurs.",
    )
    r = api("GET", "/api/stats")
    s = r.json() if r else {"total": 0}
    if not s["total"]:
        ui.empty_state("Pas encore de données", "Le tableau de bord se remplit dès les premiers documents importés.")
        return
    ui.kpi_row(
        [
            ("Documents traités", f"{s['total']}", f"{s['by_status'].get('error', 0)} en erreur"),
            ("Validés", f"{s['by_status'].get('validated', 0)}", f"{s['by_status'].get('processed', 0)} à vérifier"),
            (
                "Confiance moyenne",
                f"{s['avg_type_confidence']:.0%}" if s["avg_type_confidence"] else "—",
                f"{s['low_confidence']} sous le seuil",
            ),
            ("Temps moyen", f"{s['avg_processing_ms']:.0f} ms" if s["avg_processing_ms"] else "—", "par document"),
            (
                "Précision des champs",
                f"{s['field_accuracy']:.0%}" if s["field_accuracy"] is not None else "—",
                "sur les documents validés",
            ),
        ]
    )
    st.write("")

    col_left, r_ = st.columns(2, gap="medium")
    with col_left:
        with ui.card("c8"):
            ui.section("Répartition par type", "Nombre de documents par catégorie")
            types = [t for t in ui.TYPE_META if t in s["by_type"]]
            fig = go.Figure(
                go.Pie(
                    labels=[ui.type_label(t) for t in types],
                    values=[s["by_type"][t] for t in types],
                    marker=dict(colors=[ui.TYPE_META[t]["color"] for t in types], line=dict(color="#ffffff", width=2)),
                    hole=0.62,
                    sort=False,
                    direction="clockwise",
                    textinfo="label+value",
                    textposition="outside",
                    hovertemplate="%{label} : %{value} document(s) (%{percent})<extra></extra>",
                )
            )
            fig.update_layout(
                paper_bgcolor="#ffffff",
                plot_bgcolor="#ffffff",
                showlegend=False,
                height=300,
                margin=dict(l=30, r=30, t=20, b=20),
                annotations=[
                    dict(text=f"<b>{s['total']}</b><br>documents", showarrow=False, font=dict(size=15, color=ui.INK))
                ],
            )
            st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})
    with r_:
        with ui.card("c9"):
            ui.section("Champs les plus corrigés", "Où l'extraction se trompe le plus souvent")
            if s["corrections_by_field"]:
                items = list(s["corrections_by_field"].items())[:10][::-1]
                fig = go.Figure(
                    go.Bar(
                        x=[v for _, v in items],
                        y=[k for k, _ in items],
                        orientation="h",
                        marker=dict(color=ui.ACCENT, cornerradius=4),
                        text=[v for _, v in items],
                        textposition="outside",
                        cliponaxis=False,
                        hovertemplate="%{y} : %{x} correction(s)<extra></extra>",
                    )
                )
                fig.update_layout(
                    paper_bgcolor="#ffffff",
                    plot_bgcolor="#ffffff",
                    height=56 + 30 * len(items),
                    margin=dict(l=8, r=24, t=10, b=8),
                    bargap=0.5,
                    xaxis=dict(showgrid=False, showticklabels=False),
                    yaxis=dict(tickfont=dict(family="JetBrains Mono, monospace", size=11)),
                )
                st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})
            else:
                ui.empty_state("Aucune correction", "Les corrections apparaîtront ici après vérification.")

    r = api("GET", "/api/documents", params={"limit": 1000})
    docs = pd.DataFrame(r.json() if r else [])
    if not docs.empty and docs["type_confidence"].notna().any():
        with ui.card("c10"):
            ui.section(
                "Confiance de la classification",
                "Distribution par type — les documents à gauche du seuil (60 %) passent en revue prioritaire",
            )
            fig = go.Figure()
            for t, meta in ui.TYPE_META.items():
                sub = docs[docs["doc_type"] == t]["type_confidence"].dropna()
                if len(sub):
                    fig.add_trace(
                        go.Histogram(
                            x=sub,
                            name=meta["label"],
                            marker=dict(color=meta["color"], line=dict(color="#ffffff", width=1)),
                            xbins=dict(start=0, end=1.0001, size=0.05),
                            hovertemplate=f"{meta['label']}<br>%{{x}} : %{{y}} doc.<extra></extra>",
                        )
                    )
            fig.add_vline(
                x=0.6,
                line=dict(color=ui.INK_3, width=1, dash="dot"),
                annotation_text="seuil de revue",
                annotation_position="top left",
                annotation_font=dict(size=11, color=ui.INK_3),
            )
            fig.update_layout(
                paper_bgcolor="#ffffff",
                plot_bgcolor="#ffffff",
                barmode="stack",
                bargap=0.08,
                height=300,
                legend=dict(traceorder="normal"),
                xaxis=dict(range=[0, 1.02], tickformat=".0%", showgrid=False),
                yaxis=dict(title=None, dtick=1 if len(docs) < 15 else None),
            )
            st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})


# ------------------------------------------------------------------ navigation
PAGE_IMPORT = st.Page(page_import, title="Importer", icon=":material/upload_file:", default=True)
PAGE_REVIEW = st.Page(page_review, title="Vérification", icon=":material/fact_check:", url_path="verification")
PAGE_HISTORY = st.Page(page_history, title="Historique", icon=":material/history:", url_path="historique")
PAGE_EXPORT = st.Page(page_export, title="Export", icon=":material/download:", url_path="export")
PAGE_DASHBOARD = st.Page(
    page_dashboard, title="Tableau de bord", icon=":material/monitoring:", url_path="tableau-de-bord"
)

nav = st.navigation({"Traitement": [PAGE_IMPORT, PAGE_REVIEW], "Données": [PAGE_HISTORY, PAGE_EXPORT, PAGE_DASHBOARD]})
with st.sidebar:
    ui.sidebar_status(API, health())
nav.run()
