import hmac
import os
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import pandas as pd
import streamlit as st
from fpdf import FPDF

st.set_page_config(
    page_title="Ecossistema Comercial - Fábricas de Ração (US$)",
    page_icon="🌾",
    layout="wide",
)

SHEET_ID = "1zTclMBgggOlYfrwRQRIRvSVAVOHUdOVPA4EB1VopcHI"
ABA_PRODUTOS = "Produtos"
ABA_GARANTIAS = "Garantias_Ativos"
LOGO_PATH = "logo_cfs.png"

ESPECIES_OPCOES = ["", "Ruminantes", "Aves", "Suínos", "Pet", "Aqua", "Outros"]
PONTOS_APLICACAO = ["Misturador", "Matéria-prima", "Produto acabado", "Outros"]

CATEGORIAS_OFICIAIS = [
    "AnOx Tradicionais",
    "Novamold",
    "Dresbond",
    "Salplus",
    "AnOx Naturais",
    "Outros",
]

ETAPAS_NAVEGACAO = [
    "0. Cadastro Cliente",
    "1. Produção",
    "2. Produtos & Dosagens",
    "3. Faturamento & Proposta",
]

COLUNAS_PRODUTOS = [
    "id_produto",
    "categoria",
    "linha",
    "produto",
    "estado_fisico",
    "composicao",
    "ft_revisao",
    "ft_data",
]

COLUNAS_GARANTIAS = [
    "id_produto",
    "produto",
    "ativo_padronizado",
    "operador",
    "valor_numerico",
    "unidade",
]

PARES_DUPLA_DECLARACAO: List[Tuple[str, str]] = [
    ("Propionato de Cálcio", "Ácido Propiônico"),
    ("Formiato de Cálcio", "Ácido Fórmico"),
    ("Nitrogênio Total", "Polimetilcarbamida"),
]

SINERGISTAS = {"Ácido Cítrico", "Ácido Fosfórico", "EDTA"}


def obter_senha_app() -> str:
    try:
        return str(st.secrets.get("APP_PASSWORD", "cfs2026"))
    except Exception:
        return "cfs2026"


def montar_url_csv(nome_aba: str) -> str:
    return (
        f"https://docs.google.com/spreadsheets/d/{SHEET_ID}"
        f"/gviz/tq?tqx=out:csv&sheet={quote(nome_aba)}"
    )


def _limpar_colunas_texto(df: pd.DataFrame) -> pd.DataFrame:
    df_limpo = df.copy()
    df_limpo.columns = [str(c).strip() for c in df_limpo.columns]
    for col in df_limpo.select_dtypes(include=["object"]).columns:
        df_limpo[col] = (
            df_limpo[col]
            .fillna("")
            .astype(str)
            .str.replace(r"\s+", " ", regex=True)
            .str.strip()
        )
    return df_limpo


def fmt_br(valor: float, casas: int = 2) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def parse_numero_br(texto: Any, fallback: float = 0.0) -> Tuple[float, bool]:
    limpo = str(texto or "").strip().replace(" ", "")
    if not limpo:
        return fallback, True
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif re.match(r"^\d{1,3}(\.\d{3})+$", limpo):
        limpo = limpo.replace(".", "")
    try:
        return float(limpo), True
    except ValueError:
        return fallback, False


def input_numero_br(
    label: str,
    value: Optional[float],
    key: str,
    casas: int = 2,
    min_value: Optional[float] = None,
    max_value: Optional[float] = None,
    permitir_vazio: bool = False,
    placeholder: str = "",
) -> float:
    if key not in st.session_state:
        if permitir_vazio and (value is None or float(value) == 0.0):
            st.session_state[key] = ""
        else:
            st.session_state[key] = fmt_br(float(value or 0.0), casas)

    raw = st.text_input(label, key=key, placeholder=placeholder)
    if permitir_vazio and str(raw or "").strip() == "":
        return 0.0

    fallback = float(value or 0.0)
    num, ok = parse_numero_br(raw, fallback)
    if not ok:
        st.warning(f"Valor inválido em '{label}'. Use números (ex.: 100).")
        return fallback
    if min_value is not None and num < min_value:
        num = min_value
    if max_value is not None and num > max_value:
        num = max_value
    return num


def pdf_safe(texto: Any) -> str:
    s = str(texto or "").replace("—", "-").replace("–", "-").replace("•", "-")
    return s.encode("latin-1", "replace").decode("latin-1")


def formatar_valor_garantia(valor: float, unidade: str) -> str:
    if pd.isna(valor):
        return "-"
    if unidade.upper() == "UFC/G":
        return f"{valor:.1e} {unidade}".replace(".", ",")
    if unidade.lower() == "mg/kg":
        return f"{fmt_br(float(valor), 0)} {unidade}"
    return f"{valor:.2f}%".replace(".00%", "%").replace(".", ",")


def formatar_resumo_garantias_df(grupo: pd.DataFrame) -> str:
    partes: List[str] = []
    for _, row in grupo.iterrows():
        ativo = str(row.get("ativo_padronizado", "")).strip()
        operador = str(row.get("operador", "")).strip()
        val = row.get("valor_numerico")
        unidade = str(row.get("unidade", "")).strip()
        if not ativo:
            continue
        val_fmt = formatar_valor_garantia(val, unidade)
        prefixo = f"{operador} " if operador else ""
        partes.append(f"{ativo}: {prefixo}{val_fmt}")
    return " | ".join(partes)


def resumo_curto_ativo_pdf(id_produto: str, df_garantias: pd.DataFrame) -> str:
    gar = df_garantias[df_garantias["id_produto"] == id_produto]
    if gar.empty:
        return ""
    partes: List[str] = []
    for _, row in gar.iterrows():
        ativo = str(row.get("ativo_padronizado", "")).strip()
        val = row.get("valor_numerico")
        unidade = str(row.get("unidade", "")).strip()
        if not ativo or pd.isna(val):
            continue
        partes.append(f"{ativo} {formatar_valor_garantia(float(val), unidade)}")
    return ", ".join(partes[:3])


def normalizar_categoria_oficial(cat_raw: str, linha_raw: str, prod_raw: str) -> str:
    texto = f"{cat_raw} {linha_raw} {prod_raw}".lower()
    if "natural" in texto or "nasure" in texto:
        return "AnOx Naturais"
    if "anox" in texto or "xtendra" in texto or "bht" in texto or "bha" in texto:
        return "AnOx Tradicionais"
    if "novamold" in texto or "propical" in texto or "propiônico" in texto:
        return "Novamold"
    if "dresbond" in texto:
        return "Dresbond"
    if "salplus" in texto:
        return "Salplus"
    for oficial in CATEGORIAS_OFICIAIS:
        if cat_raw.strip().lower() == oficial.lower():
            return oficial
    return "Outros"


def ordenar_portfolio_racao(df: pd.DataFrame) -> pd.DataFrame:
    ordem_map = {nome: idx + 1 for idx, nome in enumerate(CATEGORIAS_OFICIAIS)}
    df_copia = df.copy()
    df_copia["categoria_oficial"] = df_copia.apply(
        lambda r: normalizar_categoria_oficial(
            str(r.get("categoria", "")),
            str(r.get("linha", "")),
            str(r.get("produto", "")),
        ),
        axis=1,
    )
    df_copia["_ordem"] = df_copia["categoria_oficial"].map(lambda c: ordem_map.get(c, 99))
    df_copia = df_copia.sort_values(by=["_ordem", "produto"]).drop(columns=["_ordem"])
    return df_copia.reset_index(drop=True)


@st.cache_data(ttl=300, show_spinner="Sincronizando base de produtos e garantias...")
def carregar_base_normalizada() -> Tuple[pd.DataFrame, pd.DataFrame, str, Optional[str]]:
    horario_sync = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    try:
        df_prod = _limpar_colunas_texto(pd.read_csv(montar_url_csv(ABA_PRODUTOS)))
        df_gar = _limpar_colunas_texto(pd.read_csv(montar_url_csv(ABA_GARANTIAS)))

        faltantes_prod = [c for c in ["id_produto", "categoria", "produto"] if c not in df_prod.columns]
        faltantes_gar = [
            c for c in ["id_produto", "ativo_padronizado", "valor_numerico", "unidade"]
            if c not in df_gar.columns
        ]
        if faltantes_prod:
            return pd.DataFrame(), pd.DataFrame(), horario_sync, f"Aba '{ABA_PRODUTOS}' sem colunas: {', '.join(faltantes_prod)}."
        if faltantes_gar:
            return pd.DataFrame(), pd.DataFrame(), horario_sync, f"Aba '{ABA_GARANTIAS}' sem colunas: {', '.join(faltantes_gar)}."

        df_prod = df_prod[df_prod["id_produto"] != ""].copy()
        df_gar = df_gar[df_gar["id_produto"] != ""].copy()
        df_gar["valor_numerico"] = pd.to_numeric(
            df_gar["valor_numerico"].astype(str).str.replace(",", ".", regex=False),
            errors="coerce",
        )

        for col in COLUNAS_PRODUTOS:
            if col not in df_prod.columns:
                df_prod[col] = ""
        for col in COLUNAS_GARANTIAS:
            if col not in df_gar.columns:
                df_gar[col] = ""

        resumo_garantias = (
            df_gar.groupby("id_produto")
            .apply(formatar_resumo_garantias_df)
            .reset_index(name="garantias_resumo")
        )
        df_prod = df_prod.merge(resumo_garantias, on="id_produto", how="left")
        df_prod["garantias_resumo"] = df_prod["garantias_resumo"].fillna("Sem garantia declarada")
        df_prod = ordenar_portfolio_racao(df_prod)
        return df_prod, df_gar, horario_sync, None
    except Exception as exc:
        return pd.DataFrame(), pd.DataFrame(), horario_sync, f"Falha ao conectar com a planilha base: {exc}."


def calcular_entrega_ativos(
    id_produto: str,
    dosagem_kg_ton: float,
    df_garantias: pd.DataFrame,
) -> Dict[str, Any]:
    gar_prod = df_garantias[df_garantias["id_produto"] == id_produto]
    if gar_prod.empty or dosagem_kg_ton <= 0:
        return {
            "detalhe_texto": "Sem garantia numérica aplicável" if gar_prod.empty else "Dosagem 0,000 kg/ton",
            "ppm_primarios": 0.0,
            "ppm_sinergistas": 0.0,
            "tem_ppm": False,
            "observacao_dupla": "",
        }

    ativos_presentes = set(gar_prod["ativo_padronizado"].dropna().tolist())
    ativos_excluidos_soma = set()
    notas_dupla: List[str] = []

    for excluido, mantido in PARES_DUPLA_DECLARACAO:
        if excluido in ativos_presentes and mantido in ativos_presentes:
            ativos_excluidos_soma.add(excluido)
            notas_dupla.append(f"{excluido} não somado por equivalência a {mantido}")

    detalhes: List[str] = []
    ppm_primarios = 0.0
    ppm_sinergistas = 0.0
    tem_ppm = False

    for _, row in gar_prod.iterrows():
        ativo = str(row["ativo_padronizado"]).strip()
        val = row["valor_numerico"]
        unidade = str(row["unidade"]).strip()
        if pd.isna(val):
            continue

        if unidade == "%":
            ppm_mol = dosagem_kg_ton * float(val) * 10.0
            tem_ppm = True
            detalhes.append(f"{ativo}: {fmt_br(ppm_mol, 1)} ppm")
            if ativo not in ativos_excluidos_soma:
                if ativo in SINERGISTAS:
                    ppm_sinergistas += ppm_mol
                else:
                    ppm_primarios += ppm_mol
        elif unidade.lower() == "mg/kg":
            ppm_mol = dosagem_kg_ton * (float(val) / 1000.0)
            tem_ppm = True
            detalhes.append(f"{ativo}: {fmt_br(ppm_mol, 3)} ppm")
            if ativo not in ativos_excluidos_soma:
                ppm_primarios += ppm_mol
        elif unidade.upper() == "UFC/G":
            ufc_g_substrato = dosagem_kg_ton * float(val)
            detalhes.append(f"{ativo}: {ufc_g_substrato:.2e} UFC/g".replace(".", ","))
        else:
            detalhes.append(f"{ativo}: {val} {unidade}")

    if ppm_primarios == 0.0 and ppm_sinergistas > 0.0:
        ppm_primarios = ppm_sinergistas
        ppm_sinergistas = 0.0

    return {
        "detalhe_texto": " | ".join(detalhes) if detalhes else "Não aplicável (%)",
        "ppm_primarios": ppm_primarios,
        "ppm_sinergistas": ppm_sinergistas,
        "tem_ppm": tem_ppm,
        "observacao_dupla": "; ".join(notas_dupla),
    }


def sincronizar_estado_widgets() -> None:
    """Garante que qualquer valor digitado nas caixas antes de clicar fora ou mudar de etapa seja persistido."""
    campos_cadastro = [
        "consultor_nome",
        "consultor_email",
        "consultor_telefone",
        "cliente_nome",
        "cliente_cnpj",
        "cliente_contato",
        "cliente_email",
    ]
    for campo in campos_cadastro:
        k_widget = f"in_{campo}"
        if k_widget in st.session_state:
            st.session_state[campo] = st.session_state[k_widget]

    for m in st.session_state.get("misturadores", []):
        mid = m["id"]
        if f"mist_tam_{mid}" in st.session_state:
            num, ok = parse_numero_br(st.session_state[f"mist_tam_{mid}"], float(m.get("tamanho", 0.0)))
            if ok:
                m["tamanho"] = max(num, 0.0)
        if f"mist_un_{mid}" in st.session_state:
            m["unidade"] = st.session_state[f"mist_un_{mid}"]
        if f"mist_obs_{mid}" in st.session_state:
            m["observacao"] = st.session_state[f"mist_obs_{mid}"]

    for sp in st.session_state.get("volumes_especies", []):
        sid = sp["id"]
        if f"esp_sel_{sid}" in st.session_state:
            sp["especie"] = st.session_state[f"esp_sel_{sid}"]
        if f"esp_vol_{sid}" in st.session_state:
            raw_v = str(st.session_state[f"esp_vol_{sid}"] or "").strip()
            if raw_v == "":
                sp["volume_ton"] = 0.0
            else:
                num, ok = parse_numero_br(raw_v, float(sp.get("volume_ton", 0.0)))
                if ok:
                    sp["volume_ton"] = float(round(max(num, 0.0)))
        if f"esp_obs_{sid}" in st.session_state:
            sp["observacao"] = st.session_state[f"esp_obs_{sid}"]

    for item in st.session_state.get("cesta_aplicacao", []):
        cid = item["id"]
        if f"ref_{cid}" in st.session_state:
            item["especie_ref"] = st.session_state[f"ref_{cid}"]
        if f"ponto_{cid}" in st.session_state:
            item["ponto_aplicacao"] = st.session_state[f"ponto_{cid}"]
        if f"prod_{cid}" in st.session_state:
            item["produto"] = st.session_state[f"prod_{cid}"]
        if f"dose_{cid}" in st.session_state:
            num, ok = parse_numero_br(st.session_state[f"dose_{cid}"], float(item.get("dosagem", 0.0)))
            if ok:
                item["dosagem"] = max(num, 0.0)
        if f"obs_{cid}" in st.session_state:
            item["observacao"] = st.session_state[f"obs_{cid}"]
        if f"preco_{cid}" in st.session_state:
            num, ok = parse_numero_br(st.session_state[f"preco_{cid}"], float(item.get("preco_kg", 0.0)))
            if ok:
                item["preco_kg"] = max(num, 0.0)
        if f"share_{cid}" in st.session_state:
            item["share"] = int(st.session_state[f"share_{cid}"])


def consolidar_volumes_especies(especies_lista: List[Dict[str, Any]]) -> Dict[str, float]:
    totais_por_especie: Dict[str, float] = {}
    total_geral = 0.0
    for item in especies_lista:
        esp = str(item.get("especie", "")).strip()
        vol = float(round(max(float(item.get("volume_ton", 0.0)), 0.0)))
        if not esp:
            continue
        totais_por_especie[esp] = totais_por_especie.get(esp, 0.0) + vol
        total_geral += vol

    mapa_volumes: Dict[str, float] = {}
    for esp, vol in totais_por_especie.items():
        mapa_volumes[f"Espécie: {esp}"] = vol
    mapa_volumes["Total Fábrica de Ração"] = total_geral
    return mapa_volumes


def sincronizar_cesta_com_especies(lista_produtos: List[str], mapa_volumes: Dict[str, float]) -> None:
    chaves_esp_ativas = [k for k in mapa_volumes.keys() if k != "Total Fábrica de Ração"]
    if not chaves_esp_ativas:
        return

    cesta = st.session_state.cesta_aplicacao
    prod_padrao = lista_produtos[0] if lista_produtos else ""

    if len(cesta) == 1 and str(cesta[0].get("especie_ref", "")).strip() == "":
        cesta[0]["especie_ref"] = chaves_esp_ativas[0]

    refs_existentes = {str(it.get("especie_ref", "")).strip() for it in cesta}
    for chave_esp in chaves_esp_ativas:
        if chave_esp not in refs_existentes:
            cesta.append({
                "id": st.session_state.next_id,
                "especie_ref": chave_esp,
                "ponto_aplicacao": "Misturador",
                "produto": prod_padrao,
                "dosagem": 0.0,
                "observacao": "",
                "preco_kg": 0.0,
                "share": 100,
            })
            st.session_state.next_id += 1


def _ir_para_etapa(destino_etapa: str) -> None:
    sincronizar_estado_widgets()
    st.session_state["nav_etapa"] = destino_etapa


def renderizar_setas_navegacao(indice_atual: int) -> None:
    st.markdown("---")
    col_ant, _, col_prox = st.columns([1.6, 2.8, 1.6])
    with col_ant:
        if indice_atual > 0:
            st.button(
                "⬅️ Etapa Anterior",
                key=f"nav_ant_{indice_atual}",
                use_container_width=True,
                on_click=_ir_para_etapa,
                args=(ETAPAS_NAVEGACAO[indice_atual - 1],),
            )
    with col_prox:
        if indice_atual < len(ETAPAS_NAVEGACAO) - 1:
            st.button(
                "Próxima Etapa ➡️",
                key=f"nav_prox_{indice_atual}",
                type="primary",
                use_container_width=True,
                on_click=_ir_para_etapa,
                args=(ETAPAS_NAVEGACAO[indice_atual + 1],),
            )


class PropostaCFSPDF(FPDF):
    def footer(self) -> None:
        self.set_y(-18)
        self.set_draw_color(210, 215, 220)
        self.line(15, self.get_y(), 195, self.get_y())
        self.ln(3)
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(100, 110, 120)
        self.cell(0, 5, "BRINGING SCIENCE TO EVERYDAY LIFE", align="C", ln=0)


def gerar_pdf_proposta(
    consultor_nome: str,
    consultor_email: str,
    consultor_telefone: str,
    cliente_nome: str,
    cliente_cnpj: str,
    cliente_contato: str,
    cliente_email: str,
    incoterm: str,
    destino: str,
    expedicao_dias: int,
    validade_str: str,
    pagamento: str,
    obs_gerais: str,
    modo_tecnico: bool,
    linhas_proposta: List[Dict[str, Any]],
) -> bytes:
    pdf = PropostaCFSPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=24)
    pdf.set_margins(15, 14, 15)
    pdf.add_page()

    pdf.set_xy(15, 14)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(15, 35, 65)
    pdf.cell(115, 8, pdf_safe("Proposta Comercial"), ln=1)

    pdf.set_x(15)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(90, 95, 105)
    pdf.cell(115, 5, pdf_safe(f"Emissão: {datetime.now().strftime('%d/%m/%Y')}"), ln=0)

    logo_inserido = False
    if os.path.exists(LOGO_PATH):
        try:
            pdf.image(LOGO_PATH, x=155, y=12, w=40)
            logo_inserido = True
        except Exception:
            logo_inserido = False

    if not logo_inserido:
        pdf.set_xy(125, 15)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(0, 74, 153)
        pdf.cell(70, 6, "CFS  Camlin Fine Sciences", align="R", ln=0)

    pdf.set_draw_color(0, 74, 153)
    pdf.set_line_width(0.6)
    pdf.line(15, 31, 195, 31)
    pdf.set_y(36)

    y_info = pdf.get_y()

    pdf.set_xy(15, y_info)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(0, 74, 153)
    pdf.cell(85, 5, "FORNECEDOR", ln=1)
    pdf.set_x(15)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(85, 5, pdf_safe(consultor_nome or "Consultor CFS"), ln=1)
    pdf.set_x(15)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(80, 80, 80)
    contato_forn = " | ".join([x for x in [consultor_email, consultor_telefone] if x.strip()])
    pdf.multi_cell(85, 4.5, pdf_safe(contato_forn or "Camlin Fine Sciences"))
    y_fim_forn = pdf.get_y()

    pdf.set_xy(105, y_info)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(0, 74, 153)
    pdf.cell(90, 5, "CLIENTE", ln=1)
    pdf.set_x(105)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(90, 5, pdf_safe(cliente_nome or "Não especificado"), ln=1)
    pdf.set_x(105)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(80, 80, 80)
    linha_ac_partes: List[str] = []
    if cliente_contato.strip():
        linha_ac_partes.append(f"A/C: {cliente_contato.strip()}")
    if cliente_email.strip():
        linha_ac_partes.append(cliente_email.strip())
    if cliente_cnpj.strip():
        linha_ac_partes.append(f"CNPJ: {cliente_cnpj.strip()}")
    texto_ac = " | ".join(linha_ac_partes) if linha_ac_partes else "-"
    pdf.multi_cell(90, 4.5, pdf_safe(texto_ac))
    y_fim_cli = pdf.get_y()

    pdf.set_y(max(y_fim_forn, y_fim_cli) + 8)

    col_preco = f"Preço {incoterm}"
    if modo_tecnico:
        headers = ["Produto / Descrição", "Dosagem", "Qtd. mensal", col_preco, "Custo/ton", "Observação / Aplicação"]
        widths = [50, 22, 24, 24, 22, 38]
        aligns = ["L", "C", "R", "R", "R", "L"]
    else:
        headers = ["Produto / Descrição", "Quantidade mensal", col_preco, "Observação / Aplicação"]
        widths = [64, 32, 32, 52]
        aligns = ["L", "R", "R", "L"]

    pdf.set_fill_color(15, 35, 65)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.5)
    for h, w, al in zip(headers, widths, aligns):
        pdf.cell(w, 8, pdf_safe(h), border=0, align=al, fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(30, 30, 30)
    pdf.set_draw_color(220, 225, 230)
    pdf.set_line_width(0.25)

    for idx_row, lp in enumerate(linhas_proposta):
        desc_prod = lp["produto_pdf"]
        qtd_str = f"{fmt_br(lp['qtd_mensal'], 0)} kg"
        preco_str = f"USD {fmt_br(lp['preco_kg'], 2)}/kg"
        obs_str = lp["obs_pdf"] or "-"

        if modo_tecnico:
            valores = [
                desc_prod,
                f"{fmt_br(lp['dosagem'], 3)} kg/t",
                qtd_str,
                preco_str,
                f"USD {fmt_br(lp['custo_ton'], 2)}",
                obs_str,
            ]
        else:
            valores = [desc_prod, qtd_str, preco_str, obs_str]

        line_h = 5.0
        max_lines = 1
        for val_txt, w in zip(valores, widths):
            linhas_calc = pdf.multi_cell(w - 2, line_h, pdf_safe(val_txt), split_only=True)
            max_lines = max(max_lines, len(linhas_calc))
        row_h = max(8.0, max_lines * line_h + 2.5)

        if pdf.get_y() + row_h > 268:
            pdf.add_page()

        x_start = 15.0
        y_start = pdf.get_y()
        if idx_row % 2 == 1:
            pdf.set_fill_color(246, 248, 251)
            pdf.rect(x_start, y_start, sum(widths), row_h, style="F")

        cur_x = x_start
        for val_txt, w, al in zip(valores, widths, aligns):
            pdf.set_xy(cur_x + 1, y_start + 1.2)
            pdf.multi_cell(w - 2, line_h, pdf_safe(val_txt), border=0, align=al)
            cur_x += w

        pdf.line(x_start, y_start + row_h, x_start + sum(widths), y_start + row_h)
        pdf.set_y(y_start + row_h)

    pdf.ln(8)

    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 35, 65)
    pdf.cell(0, 6, pdf_safe("Condições Comerciais"), ln=1)
    pdf.ln(1)

    incoterm_full = f"{incoterm} - {destino}" if destino.strip() else incoterm
    condicoes = [
        ("Incoterm:", incoterm_full),
        ("Expedição:", f"{expedicao_dias} dias úteis"),
        ("Validade da proposta:", validade_str),
        ("Pagamento:", pagamento),
    ]
    for rotulo, valor in condicoes:
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(50, 55, 65)
        pdf.cell(42, 5.5, pdf_safe(rotulo), ln=0)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(30, 30, 30)
        pdf.cell(0, 5.5, pdf_safe(valor), ln=1)

    if obs_gerais.strip():
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(70, 75, 85)
        pdf.cell(0, 5, pdf_safe("Observações Gerais:"), ln=1)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(60, 60, 60)
        pdf.multi_cell(0, 4.5, pdf_safe(obs_gerais.strip()))

    saida = pdf.output()
    return bytes(saida) if isinstance(saida, (bytes, bytearray)) else saida.encode("latin-1")


def inicializar_sessao(lista_produtos: List[str]) -> None:
    defaults: Dict[str, Any] = {
        "nav_etapa": ETAPAS_NAVEGACAO[0],
        "consultor_nome": "",
        "consultor_email": "",
        "consultor_telefone": "",
        "cliente_nome": "",
        "cliente_cnpj": "",
        "cliente_contato": "",
        "cliente_email": "",
        "next_misturador_id": 2,
        "next_especie_id": 2,
        "next_id": 3,
        "crm_historico": [],
        "incoterm": "CIF",
        "destino": "",
        "expedicao_dias": 5,
        "validade_proposta": date.today() + timedelta(days=30),
        "pagamento": "30 dias",
        "obs_gerais_pdf": "",
        "incluir_obs_na_proposta": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    if "misturadores" not in st.session_state:
        st.session_state.misturadores = [
            {
                "id": 1,
                "tamanho": 0.0,
                "unidade": "kg",
                "observacao": "",
            }
        ]

    if "volumes_especies" not in st.session_state:
        st.session_state.volumes_especies = [
            {
                "id": 1,
                "especie": "",
                "volume_ton": 0.0,
                "observacao": "",
            }
        ]

    prod_inicial = lista_produtos[0] if lista_produtos else ""
    if "cesta_aplicacao" not in st.session_state:
        st.session_state.cesta_aplicacao = [
            {
                "id": 1,
                "especie_ref": "",
                "ponto_aplicacao": "Misturador",
                "produto": prod_inicial,
                "dosagem": 0.0,
                "observacao": "",
                "preco_kg": 0.0,
                "share": 100,
            }
        ]


def autenticar_usuario() -> bool:
    if "autenticado" not in st.session_state:
        st.session_state.autenticado = False
    if st.session_state.autenticado:
        return True

    st.title("🔒 Autenticação Restrita")
    st.markdown("Insira a senha de acesso para utilizar o Ecossistema Comercial para Fábricas de Ração.")
    senha_digitada = st.text_input("Senha de Acesso:", type="password")
    if st.button("Entrar", type="primary"):
        if hmac.compare_digest(senha_digitada, obter_senha_app()):
            st.session_state.autenticado = True
            st.rerun()
        else:
            st.error("Senha incorreta. Verifique e tente novamente.")
    return False


def main() -> None:
    if not autenticar_usuario():
        return

    st.title("🌾 Ecossistema Comercial - Fábricas de Ração (US$)")

    df_produtos, df_garantias, horario_sync, erro_carga = carregar_base_normalizada()

    with st.sidebar:
        if erro_carga:
            st.error("Falha na sincronização")
        else:
            st.success(f"Base conectada: {len(df_produtos)} produtos | {len(df_garantias)} garantias")
            st.caption(f"Última sincronização: {horario_sync}")

        if st.button("🔄 Atualizar Base", use_container_width=True):
            carregar_base_normalizada.clear()
            st.rerun()

        st.markdown("---")
        st.header("🧭 Navegação")
        if "nav_etapa" not in st.session_state:
            st.session_state["nav_etapa"] = ETAPAS_NAVEGACAO[0]
        modulo = st.radio(
            "Selecione a Etapa:",
            ETAPAS_NAVEGACAO,
            key="nav_etapa",
            on_change=sincronizar_estado_widgets,
        )

    if erro_carga or df_produtos.empty:
        st.error(erro_carga or "A base de dados retornou vazia.")
        return

    lista_produtos = df_produtos["produto"].tolist()
    mapa_produtos = df_produtos.set_index("produto").to_dict(orient="index")

    inicializar_sessao(lista_produtos)
    sincronizar_estado_widgets()
    mapa_volumes = consolidar_volumes_especies(st.session_state.volumes_especies)
    sincronizar_cesta_com_especies(lista_produtos, mapa_volumes)
    total_fabrica_ton = mapa_volumes.get("Total Fábrica de Ração", 0.0)

    if modulo == ETAPAS_NAVEGACAO[0]:
        st.header("0. Cadastro Cliente")
        col_forn, col_cli = st.columns(2)
        with col_forn:
            st.subheader("👔 Dados do Fornecedor (Consultor CFS)")
            st.session_state.consultor_nome = st.text_input("Nome do Consultor:", value=st.session_state.consultor_nome, key="in_consultor_nome", placeholder="Ex.: Consultor CFS")
            st.session_state.consultor_email = st.text_input("E-mail Corporativo:", value=st.session_state.consultor_email, key="in_consultor_email", placeholder="nome.sobrenome@camlinfs.com")
            st.session_state.consultor_telefone = st.text_input("Telefone / WhatsApp:", value=st.session_state.consultor_telefone, key="in_consultor_telefone", placeholder="+55 (19) 99999-9999")
        with col_cli:
            st.subheader("🏭 Dados da Fábrica de Ração / Cliente")
            st.session_state.cliente_nome = st.text_input("Nome da Empresa / Fábrica:", value=st.session_state.cliente_nome, key="in_cliente_nome", placeholder="Ex.: Ração Norte Ltda")
            st.session_state.cliente_cnpj = st.text_input("CNPJ:", value=st.session_state.cliente_cnpj, key="in_cliente_cnpj", placeholder="00.000.000/0001-00")
            st.session_state.cliente_contato = st.text_input("Responsável / Nutricionista (A/C):", value=st.session_state.cliente_contato, key="in_cliente_contato", placeholder="Ex.: Responsável Técnico")
            st.session_state.cliente_email = st.text_input("E-mail do Cliente:", value=st.session_state.cliente_email, key="in_cliente_email", placeholder="contato@empresa.com.br")

        st.markdown("---")
        st.subheader("🗂️ Histórico de Simulações Salvas na Sessão")
        if st.button("💾 Salvar Simulação Atual no CRM", type="primary"):
            sincronizar_estado_widgets()
            if not st.session_state.cliente_nome.strip():
                st.warning("Preencha o Nome da Empresa antes de salvar.")
            else:
                st.session_state.crm_historico.append({
                    "Data/Hora": datetime.now().strftime("%d/%m/%Y %H:%M"),
                    "Consultor": st.session_state.consultor_nome.strip(),
                    "Cliente": st.session_state.cliente_nome.strip(),
                    "CNPJ": st.session_state.cliente_cnpj.strip(),
                    "Contato": st.session_state.cliente_contato.strip(),
                    "Misturadores": len(st.session_state.misturadores),
                    "Total Ração (ton/mês)": fmt_br(total_fabrica_ton, 0),
                    "Itens na Cesta": len(st.session_state.cesta_aplicacao),
                })
                st.success(f"Simulação para '{st.session_state.cliente_nome}' salva no histórico.")

        if st.session_state.crm_historico:
            df_crm = pd.DataFrame(st.session_state.crm_historico)
            st.dataframe(df_crm, use_container_width=True, hide_index=True)
            st.download_button(
                label="⬇️ Exportar Histórico CRM (CSV)",
                data=df_crm.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"crm_fabrica_racao_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
            )
        else:
            st.info("Nenhuma simulação salva nesta sessão ainda.")

        renderizar_setas_navegacao(0)

    elif modulo == ETAPAS_NAVEGACAO[1]:
        st.header("1. Produção")
        if st.session_state.cliente_nome:
            st.info(f"🏭 **Fábrica Ativa:** {st.session_state.cliente_nome}")

        st.subheader("⚙️ Misturadores da Fábrica")
        st.caption("Cadastre um ou mais misturadores e registre observações internas de coleta.")

        mist_remover: List[int] = []
        total_batelada_ton = 0.0

        for idx, m in enumerate(st.session_state.misturadores):
            mc1, mc2, mc3, mc4 = st.columns([2.2, 1.3, 4.5, 0.9])
            with mc1:
                m["tamanho"] = input_numero_br(
                    f"Tamanho Misturador #{idx + 1}:",
                    value=float(m.get("tamanho", 0.0)),
                    key=f"mist_tam_{m['id']}",
                    casas=0,
                    min_value=0.0,
                    permitir_vazio=True,
                    placeholder="Ex.: 2.000",
                )
            with mc2:
                un_atual = m.get("unidade", "kg")
                m["unidade"] = st.selectbox(
                    f"Unidade #{idx + 1}:",
                    options=["kg", "ton"],
                    index=0 if un_atual == "kg" else 1,
                    key=f"mist_un_{m['id']}",
                )
            with mc3:
                m["observacao"] = st.text_input(
                    f"Observação Misturador #{idx + 1} (uso interno):",
                    value=str(m.get("observacao", "")),
                    key=f"mist_obs_{m['id']}",
                    placeholder="Ex.: Linha principal, tempo de mistura, restrição...",
                )
            with mc4:
                st.write("")
                st.write("")
                if len(st.session_state.misturadores) > 1:
                    if st.button("🗑️", key=f"del_mist_{m['id']}", use_container_width=True):
                        mist_remover.append(m["id"])

            val_ton = float(m["tamanho"]) / 1000.0 if m["unidade"] == "kg" else float(m["tamanho"])
            total_batelada_ton += val_ton

        if mist_remover:
            st.session_state.misturadores = [x for x in st.session_state.misturadores if x["id"] not in mist_remover]
            st.rerun()

        if st.button("➕ Adicionar misturador"):
            sincronizar_estado_widgets()
            st.session_state.misturadores.append({
                "id": st.session_state.next_misturador_id,
                "tamanho": 0.0,
                "unidade": "kg",
                "observacao": "",
            })
            st.session_state.next_misturador_id += 1
            st.rerun()

        st.caption(f"Capacidade somada dos misturadores: **{fmt_br(total_batelada_ton, 2)} ton/batelada** ({len(st.session_state.misturadores)} misturador(es)).")

        st.markdown("---")
        st.subheader("🐾 Volumes por Espécie (ton/mês)")
        st.caption("Selecione a espécie, informe o volume mensal e preencha a observação interna.")

        esp_remover: List[int] = []
        for idx, sp in enumerate(st.session_state.volumes_especies):
            ec1, ec2, ec3, ec4 = st.columns([2.4, 2.0, 4.7, 0.9])
            with ec1:
                esp_atual = str(sp.get("especie", ""))
                esp_idx = ESPECIES_OPCOES.index(esp_atual) if esp_atual in ESPECIES_OPCOES else 0
                sp["especie"] = st.selectbox(
                    f"Espécie #{idx + 1}:",
                    options=ESPECIES_OPCOES,
                    index=esp_idx,
                    key=f"esp_sel_{sp['id']}",
                    format_func=lambda x: "Selecione..." if x == "" else x,
                )
            with ec2:
                sp["volume_ton"] = float(
                    round(
                        input_numero_br(
                            f"Volume (ton/mês) #{idx + 1}:",
                            value=float(sp.get("volume_ton", 0.0)),
                            key=f"esp_vol_{sp['id']}",
                            casas=0,
                            min_value=0.0,
                            permitir_vazio=True,
                            placeholder="Ex.: 5.000",
                        )
                    )
                )
            with ec3:
                sp["observacao"] = st.text_input(
                    f"Observação Espécie #{idx + 1} (uso interno):",
                    value=str(sp.get("observacao", "")),
                    key=f"esp_obs_{sp['id']}",
                    placeholder="Ex.: Fases, peletizada/farelada, linha de óleo...",
                )
            with ec4:
                st.write("")
                st.write("")
                if len(st.session_state.volumes_especies) > 1:
                    if st.button("🗑️", key=f"del_esp_{sp['id']}", use_container_width=True):
                        esp_remover.append(sp["id"])

        if esp_remover:
            st.session_state.volumes_especies = [x for x in st.session_state.volumes_especies if x["id"] not in esp_remover]
            st.rerun()

        if st.button("➕ Adicionar espécie"):
            sincronizar_estado_widgets()
            st.session_state.volumes_especies.append({
                "id": st.session_state.next_especie_id,
                "especie": "",
                "volume_ton": 0.0,
                "observacao": "",
            })
            st.session_state.next_especie_id += 1
            st.rerun()

        mapa_volumes = consolidar_volumes_especies(st.session_state.volumes_especies)
        sincronizar_cesta_com_especies(lista_produtos, mapa_volumes)
        total_fabrica_ton = mapa_volumes.get("Total Fábrica de Ração", 0.0)

        st.markdown("---")
        st.success(f"📊 **Volume Total da Fábrica de Ração:** {fmt_br(total_fabrica_ton, 0)} ton/mês")
        chaves_esp = [k for k in mapa_volumes.keys() if k != "Total Fábrica de Ração"]
        if chaves_esp:
            cols_esp = st.columns(min(len(chaves_esp), 4))
            for i, chave in enumerate(chaves_esp):
                cols_esp[i % len(cols_esp)].metric(chave, f"{fmt_br(mapa_volumes[chave], 0)} ton/mês")

        renderizar_setas_navegacao(1)

    elif modulo == ETAPAS_NAVEGACAO[2]:
        st.header("2. Produtos & Dosagens")
        if st.session_state.cliente_nome:
            st.info(f"🏭 **Fábrica Ativa:** {st.session_state.cliente_nome} | **Volume Total:** {fmt_br(total_fabrica_ton, 0)} ton/mês")

        chaves_esp_ativas = [k for k in mapa_volumes.keys() if k != "Total Fábrica de Ração"]
        if chaves_esp_ativas:
            st.caption("🐾 **Espécies carregadas da Etapa 1:** " + " | ".join(
                f"{k.replace('Espécie: ', '')} ({fmt_br(mapa_volumes[k], 0)} ton/mês)" for k in chaves_esp_ativas
            ))

        with st.expander("🔍 Consultar Catálogo Oficial (6 Categorias) e Filtrar por Princípio Ativo", expanded=True):
            cats_presentes = [c for c in CATEGORIAS_OFICIAIS if c in df_produtos["categoria_oficial"].unique()]
            est_disp = sorted(df_produtos["estado_fisico"].dropna().unique().tolist())
            ativos_disp = sorted(df_garantias["ativo_padronizado"].dropna().unique().tolist())

            col_f1, col_f2, col_f3, col_f4 = st.columns([2.2, 1.8, 2.2, 2.0])
            with col_f1:
                f_cat = st.multiselect("Categoria (6 linhas oficiais):", options=cats_presentes, default=cats_presentes)
            with col_f2:
                f_est = st.multiselect("Estado Físico:", options=est_disp, default=est_disp)
            with col_f3:
                f_ativos = st.multiselect("Conter Princípio(s) Ativo(s):", options=ativos_disp)
            with col_f4:
                f_especies_ref = st.multiselect(
                    "Espécies da Fábrica (Etapa 1):",
                    options=chaves_esp_ativas,
                    default=chaves_esp_ativas,
                )

            if f_especies_ref:
                st.caption("Espécies selecionadas: " + ", ".join(
                    f"{e.replace('Espécie: ', '')}: {fmt_br(mapa_volumes.get(e, 0.0), 0)} ton/mês" for e in f_especies_ref
                ))

            df_ft_view = df_produtos.copy()
            if f_cat:
                df_ft_view = df_ft_view[df_ft_view["categoria_oficial"].isin(f_cat)]
            if f_est:
                df_ft_view = df_ft_view[df_ft_view["estado_fisico"].isin(f_est)]
            if f_ativos:
                ids_validos = set(df_ft_view["id_produto"].tolist())
                for atv in f_ativos:
                    ids_com_ativo = set(df_garantias.loc[df_garantias["ativo_padronizado"] == atv, "id_produto"].tolist())
                    ids_validos &= ids_com_ativo
                df_ft_view = df_ft_view[df_ft_view["id_produto"].isin(ids_validos)]

            colunas_exibicao = ["categoria_oficial", "produto", "estado_fisico", "garantias_resumo", "composicao", "ft_revisao", "ft_data"]
            if df_ft_view.empty:
                st.warning("Nenhum produto encontrado com a combinação de filtros selecionada.")
            else:
                st.dataframe(
                    df_ft_view[colunas_exibicao].rename(columns={
                        "categoria_oficial": "Categoria",
                        "produto": "Produto",
                        "estado_fisico": "Estado Físico",
                        "garantias_resumo": "Garantias Declaradas",
                        "composicao": "Composição (Referência)",
                        "ft_revisao": "Revisão FT",
                        "ft_data": "Data FT",
                    }),
                    use_container_width=True,
                    hide_index=True,
                )

        st.markdown("---")
        st.subheader("🛒 Cesta de Aplicação (Espécie, Ponto de Aplicação & Observação)")

        opcoes_ref_volume = list(mapa_volumes.keys())
        itens_para_remover: List[int] = []
        itens_para_duplicar: List[Dict[str, Any]] = []
        resumo_cesta: List[Dict[str, Any]] = []
        total_kg_geral = 0.0

        for idx, item in enumerate(st.session_state.cesta_aplicacao):
            c1, c2, c3, c4, c5, c6, c7 = st.columns([1.9, 1.7, 2.5, 1.3, 2.1, 0.9, 0.6])
            with c1:
                ref_atual = item.get("especie_ref", opcoes_ref_volume[0])
                ref_idx = opcoes_ref_volume.index(ref_atual) if ref_atual in opcoes_ref_volume else 0
                item["especie_ref"] = st.selectbox(f"Volume/Espécie #{idx + 1}:", options=opcoes_ref_volume, index=ref_idx, key=f"ref_{item['id']}")
            with c2:
                ponto_atual = item.get("ponto_aplicacao", PONTOS_APLICACAO[0])
                ponto_idx = PONTOS_APLICACAO.index(ponto_atual) if ponto_atual in PONTOS_APLICACAO else 0
                item["ponto_aplicacao"] = st.selectbox(f"Ponto #{idx + 1}:", options=PONTOS_APLICACAO, index=ponto_idx, key=f"ponto_{item['id']}")
            with c3:
                prod_idx = lista_produtos.index(item["produto"]) if item["produto"] in lista_produtos else 0
                item["produto"] = st.selectbox(f"Produto #{idx + 1}:", options=lista_produtos, index=prod_idx, key=f"prod_{item['id']}")
            with c4:
                item["dosagem"] = input_numero_br(
                    f"kg/ton #{idx + 1}:",
                    value=float(item.get("dosagem", 0.0)),
                    key=f"dose_{item['id']}",
                    casas=3,
                    min_value=0.0,
                )
            with c5:
                item["observacao"] = st.text_input(
                    f"Observação #{idx + 1}:",
                    value=str(item.get("observacao", "")),
                    key=f"obs_{item['id']}",
                    placeholder="Ex.: Linha de óleo, pós-pellet...",
                )
            with c6:
                st.write("")
                st.write("")
                if st.button("➕ Dup", key=f"dup_{item['id']}", use_container_width=True):
                    sincronizar_estado_widgets()
                    itens_para_duplicar.append(item.copy())
            with c7:
                st.write("")
                st.write("")
                if len(st.session_state.cesta_aplicacao) > 1:
                    if st.button("🗑️", key=f"del_{item['id']}", use_container_width=True):
                        sincronizar_estado_widgets()
                        itens_para_remover.append(item["id"])

            vol_base = float(mapa_volumes.get(item["especie_ref"], 0.0))
            consumo_linha_kg = vol_base * float(item["dosagem"])
            total_kg_geral += consumo_linha_kg
            info_p = mapa_produtos.get(item["produto"], {})
            id_prod = str(info_p.get("id_produto", ""))
            est_fisico = str(info_p.get("estado_fisico", ""))
            comp_str = str(info_p.get("composicao", ""))
            rev_ft = str(info_p.get("ft_revisao", ""))
            entrega = calcular_entrega_ativos(id_prod, float(item["dosagem"]), df_garantias)

            nota_dupla = f" *(Nota: {entrega['observacao_dupla']})*" if entrega["observacao_dupla"] else ""
            st.caption(
                f"📌 **{item['produto']} ({est_fisico} | {rev_ft})** | **Ponto:** {item['ponto_aplicacao']} | "
                f"**Entrega:** {entrega['detalhe_texto']}{nota_dupla} | **Composição:** {comp_str}"
            )
            st.markdown("---")

            resumo_cesta.append({
                "Ponto": idx + 1,
                "Volume / Espécie": item["especie_ref"],
                "Volume (ton/mês)": fmt_br(vol_base, 0),
                "Ponto de Aplicação": item["ponto_aplicacao"],
                "Produto Comercial": item["produto"],
                "Estado Físico": est_fisico,
                "Dosagem (kg/ton)": fmt_br(float(item["dosagem"]), 3),
                "Entrega por Molécula": entrega["detalhe_texto"],
                "Ativos Primários (ppm)": fmt_br(entrega["ppm_primarios"], 2) if entrega["tem_ppm"] else "N/A",
                "Observação": item["observacao"],
                "Consumo Mensal (kg)": fmt_br(consumo_linha_kg, 2),
            })

        if itens_para_duplicar:
            for it in itens_para_duplicar:
                novo_item = it.copy()
                novo_item["id"] = st.session_state.next_id
                st.session_state.cesta_aplicacao.append(novo_item)
                st.session_state.next_id += 1
            st.rerun()

        if itens_para_remover:
            st.session_state.cesta_aplicacao = [it for it in st.session_state.cesta_aplicacao if it["id"] not in itens_para_remover]
            st.rerun()

        if st.button("➕ Adicionar Nova Linha de Aplicação"):
            sincronizar_estado_widgets()
            st.session_state.cesta_aplicacao.append({
                "id": st.session_state.next_id,
                "especie_ref": opcoes_ref_volume[0] if opcoes_ref_volume else "Total Fábrica de Ração",
                "ponto_aplicacao": "Misturador",
                "produto": lista_produtos[0] if lista_produtos else "",
                "dosagem": 0.0,
                "observacao": "",
                "preco_kg": 0.0,
                "share": 100,
            })
            st.session_state.next_id += 1
            st.rerun()

        df_resumo = pd.DataFrame(resumo_cesta)
        st.subheader("📋 Quadro Consolidado de Consumo e Entrega em ppm")
        st.dataframe(df_resumo, use_container_width=True, hide_index=True)
        st.success(f"📦 **Volume Físico Total Estimado na Conta:** {fmt_br(total_kg_geral, 2)} kg / mês")

        renderizar_setas_navegacao(2)

    elif modulo == ETAPAS_NAVEGACAO[3]:
        st.header("3. Faturamento & Proposta")
        if st.session_state.cliente_nome:
            st.info(f"🏭 **Fábrica Ativa:** {st.session_state.cliente_nome} (CNPJ: {st.session_state.cliente_cnpj or 'N/A'})")

        linhas_financeiro: List[Dict[str, Any]] = []
        linhas_proposta_pdf: List[Dict[str, Any]] = []
        fat_mensal_total = 0.0
        fat_anual_total = 0.0
        vol_faturado_total = 0.0

        for idx, item in enumerate(st.session_state.cesta_aplicacao):
            vol_base = float(mapa_volumes.get(item.get("especie_ref", ""), 0.0))
            dosagem = float(item["dosagem"])
            consumo_kg_100 = vol_base * dosagem
            info_p = mapa_produtos.get(item["produto"], {})
            id_prod = str(info_p.get("id_produto", ""))
            entrega = calcular_entrega_ativos(id_prod, dosagem, df_garantias)
            ativos_curto = resumo_curto_ativo_pdf(id_prod, df_garantias)

            c_fin1, c_fin2, c_fin3, c_fin4 = st.columns([3, 2, 2, 3])
            with c_fin1:
                st.markdown(f"**{idx + 1}. {item['produto']}** *({item.get('especie_ref', '')} | {item.get('ponto_aplicacao', '')})*")
                st.caption(f"Dosagem: {fmt_br(dosagem, 3)} kg/ton | {entrega['detalhe_texto']} | Obs: {item.get('observacao') or 'N/A'}")
            with c_fin2:
                item["preco_kg"] = input_numero_br(
                    f"Preço US$/kg (#{idx + 1}):",
                    value=float(item.get("preco_kg", 0.0)),
                    key=f"preco_{item['id']}",
                    casas=2,
                    min_value=0.0,
                )
            with c_fin3:
                item["share"] = st.slider(
                    f"Share % (#{idx + 1}):",
                    min_value=10,
                    max_value=100,
                    value=int(item.get("share", 100)),
                    step=10,
                    key=f"share_{item['id']}",
                )

            preco_kg = float(item["preco_kg"])
            share = int(item["share"])
            consumo_real_kg = consumo_kg_100 * (share / 100.0)
            faturamento_item = consumo_real_kg * preco_kg
            custo_ton_tratada = dosagem * preco_kg

            vol_faturado_total += consumo_real_kg
            fat_mensal_total += faturamento_item
            fat_anual_total += faturamento_item * 12.0

            with c_fin4:
                st.metric(
                    label=f"Faturamento Item #{idx + 1}",
                    value=f"US$ {fmt_br(faturamento_item, 2)} /mês",
                    delta=f"Custo Tratamento: US$ {fmt_br(custo_ton_tratada, 2)} /ton",
                )
            st.markdown("---")

            linhas_financeiro.append({
                "Volume / Espécie": item.get("especie_ref", ""),
                "Ponto de Aplicação": item.get("ponto_aplicacao", ""),
                "Produto": item["produto"],
                "Dosagem (kg/ton)": fmt_br(dosagem, 3),
                "Entrega por Molécula": entrega["detalhe_texto"],
                "Observação": item.get("observacao", ""),
                "Custo Tratamento (US$/ton)": fmt_br(custo_ton_tratada, 2),
                "Share (%)": f"{share}%",
                "Volume Faturado (kg/mês)": fmt_br(consumo_real_kg, 2),
                "Preço Unitário (US$/kg)": fmt_br(preco_kg, 2),
                "Faturamento Mensal (US$)": fmt_br(faturamento_item, 2),
                "Faturamento Anual (US$)": fmt_br(faturamento_item * 12.0, 2),
            })

            obs_item_limpa = item.get("observacao", "").strip()
            ponto_label = item.get("ponto_aplicacao", "")
            obs_pdf_txt = (
                f"{ponto_label} - {obs_item_limpa}"
                if (st.session_state.incluir_obs_na_proposta and obs_item_limpa)
                else ponto_label
            )

            nome_pdf = f"{item['produto']} ({ativos_curto})" if ativos_curto else item["produto"]
            linhas_proposta_pdf.append({
                "produto_pdf": nome_pdf,
                "dosagem": dosagem,
                "qtd_mensal": consumo_real_kg,
                "preco_kg": preco_kg,
                "custo_ton": custo_ton_tratada,
                "obs_pdf": obs_pdf_txt,
            })

        df_fin = pd.DataFrame(linhas_financeiro)
        st.subheader("💼 Resumo Executivo da Conta (US$)")
        st.dataframe(df_fin, use_container_width=True, hide_index=True)

        r1, r2, r3 = st.columns(3)
        r1.metric("Volume Total Faturado (com Share)", f"{fmt_br(vol_faturado_total, 1)} kg/mês")
        r2.metric("Faturamento Mensal Consolidado", f"US$ {fmt_br(fat_mensal_total, 2)}")
        r3.metric("Potencial Anualizado da Conta", f"US$ {fmt_br(fat_anual_total, 2)}")

        st.markdown("---")
        st.subheader("📄 Emissão de Proposta Comercial em PDF (US$)")

        modo_proposta = st.radio(
            "Formato da Tabela no PDF:",
            [
                "Comercial Enxuta (Produto, Qtd., Preço, Observação)",
                "Técnica-Comercial (+ Dosagem kg/ton e Custo/ton USD)",
            ],
            horizontal=True,
        )
        eh_tecnico = modo_proposta.startswith("Técnica")

        st.session_state.incluir_obs_na_proposta = st.checkbox(
            "Incluir observações internas dos itens na proposta PDF",
            value=bool(st.session_state.incluir_obs_na_proposta),
        )

        cond1, cond2, cond3, cond4 = st.columns([1.2, 2.3, 1.5, 1.8])
        with cond1:
            st.session_state.incoterm = st.selectbox("Incoterm:", options=["CIF", "FOB"], index=0 if st.session_state.incoterm == "CIF" else 1)
        with cond2:
            st.session_state.destino = st.text_input("Cidade / UF de Destino:", value=st.session_state.destino, placeholder="Ex.: Uberlândia/MG")
        with cond3:
            st.session_state.expedicao_dias = int(
                round(
                    input_numero_br(
                        "Expedição (dias úteis):",
                        value=float(st.session_state.expedicao_dias),
                        key="in_expedicao_dias",
                        casas=0,
                        min_value=1.0,
                        max_value=90.0,
                    )
                )
            )
        with cond4:
            st.session_state.validade_proposta = st.date_input("Validade da proposta:", value=st.session_state.validade_proposta, format="DD/MM/YYYY")

        cond5, cond6 = st.columns([1.5, 3.5])
        with cond5:
            st.session_state.pagamento = st.text_input("Condição de Pagamento:", value=st.session_state.pagamento, placeholder="Ex.: 30 dias")
        with cond6:
            st.session_state.obs_gerais_pdf = st.text_input("Observações Gerais (opcional):", value=st.session_state.obs_gerais_pdf, placeholder="Ex.: Valores expressos em Dólar (US$).")

        pdf_bytes = gerar_pdf_proposta(
            consultor_nome=st.session_state.consultor_nome,
            consultor_email=st.session_state.consultor_email,
            consultor_telefone=st.session_state.consultor_telefone,
            cliente_nome=st.session_state.cliente_nome,
            cliente_cnpj=st.session_state.cliente_cnpj,
            cliente_contato=st.session_state.cliente_contato,
            cliente_email=st.session_state.cliente_email,
            incoterm=st.session_state.incoterm,
            destino=st.session_state.destino,
            expedicao_dias=int(st.session_state.expedicao_dias),
            validade_str=st.session_state.validade_proposta.strftime("%d/%m/%Y"),
            pagamento=st.session_state.pagamento,
            obs_gerais=st.session_state.obs_gerais_pdf,
            modo_tecnico=eh_tecnico,
            linhas_proposta=linhas_proposta_pdf,
        )

        nome_arq_cli = (st.session_state.cliente_nome or "fabrica_racao").strip().replace(" ", "_")
        st.download_button(
            label="⬇️ Baixar Proposta Comercial (.PDF)",
            data=pdf_bytes,
            file_name=f"Proposta_Comercial_{nome_arq_cli}_{datetime.now().strftime('%Y%m%d')}.pdf",
            mime="application/pdf",
            type="primary",
        )

        renderizar_setas_navegacao(3)


if __name__ == "__main__":
    main()
