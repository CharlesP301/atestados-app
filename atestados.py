import streamlit as st
import gspread
import pandas as pd
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from datetime import datetime, date
from zoneinfo import ZoneInfo
from io import BytesIO
import urllib.parse

# ──────────────────────────────────────────────
# CONFIGURAÇÕES
# ──────────────────────────────────────────────

WHATSAPP_NUMERO = "5542984013740"  # Substitua pelo número da SST com DDI+DDD (sem espaços ou símbolos)

FILIAIS_POR_SEGMENTO = {
    "MERCADO": [
        "M IVASKO GETÚLIO", "M MARI IRA", "M MARI SMS", "M IVASKO DEZENOVE",
        "M IVASKO NOCA", "M IVASKO VICENTE", "M MARI LDS", "M NEW",
        "M MARI PG02", "M MARI PG"
    ],
    "POSTOS": [
        "P S CAROLINE", "P C CALED IMBITUVA", "P C SALDANHA", "P C CALED XV",
        "P C CAROLINE FILIAL", "P C ALADIM", "P C PITANGA", "P C KENNEDY",
        "P C PALMEIRA ST FELICIDADE", "P C PGPOSECOL", "P C MASTER",
        "P C RVERNALHA", "P C MOTIVAÇÃO", "P C PALMEIRA", "P C POSECOL",
        "P S P CENTRAL", "P S P MANSA", "P C PRUDE", "P C TRAJANO",
        "P C VICENTE", "P C BOEING"
    ],
    "GÁS": [
        "T G LEVE GAS", "T G LEVE LAG", "T O GAS MAIS TB", "T O P GAS"
    ],
    "OUTROS": []
}

STATUS = ["SOLICITADO", "APROVADO", "REPROVADO", "ENTREGUE"]

CABECALHO = [
    "protocolo", "data_envio", "nome", "matricula",
    "segmento", "filial",
    "data_atestado", "periodo_afastamento",
    "medico_crm", "cid",
    "arquivo_nome", "arquivo_url",
    "status", "observacao_rh"
]

# ──────────────────────────────────────────────
# CONEXÃO GOOGLE
# ──────────────────────────────────────────────

@st.cache_resource
def conectar_sheets():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"], scopes=scopes
    )
    client = gspread.authorize(creds)
    aba = client.open("Atestados").worksheet("atestados")
    return aba


@st.cache_resource
def conectar_drive():
    scopes = [
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"], scopes=scopes
    )
    return build("drive", "v3", credentials=creds)


def get_proximo_protocolo(aba):
    valores = aba.col_values(1)[1:]
    ids = [int(v) for v in valores if str(v).strip().isdigit()]
    return max(ids, default=0) + 1


# ──────────────────────────────────────────────
# FUNÇÕES DE DADOS
# ──────────────────────────────────────────────

def upload_drive(arquivo_bytes, nome_arquivo, mime_type):
    """Faz upload do arquivo no Google Drive e retorna o link público."""
    drive = conectar_drive()
    folder_id = st.secrets.get("drive_folder_id", None)

    metadata = {"name": nome_arquivo}
    if folder_id:
        metadata["parents"] = [folder_id]

    media = MediaIoBaseUpload(BytesIO(arquivo_bytes), mimetype=mime_type)
    arquivo = drive.files().create(
        body=metadata,
        media_body=media,
        fields="id, webViewLink"
    ).execute()

    drive.permissions().create(
        fileId=arquivo["id"],
        body={"type": "anyone", "role": "reader"}
    ).execute()

    return arquivo.get("webViewLink", "")


def salvar_atestado(nome, matricula, segmento, filial, data_atestado,
                    periodo, medico_crm, cid, arquivo_nome, arquivo_url):
    aba = conectar_sheets()
    protocolo = get_proximo_protocolo(aba)
    agora = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M")

    aba.append_rows([[
        protocolo, agora, nome.strip(), matricula.strip(),
        segmento, filial,
        data_atestado, periodo,
        medico_crm.strip(), cid.strip(),
        arquivo_nome, arquivo_url,
        "SOLICITADO", ""
    ]])
    return protocolo, agora


def carregar_atestados():
    aba = conectar_sheets()
    dados = aba.get_all_records()
    if not dados:
        return pd.DataFrame(columns=CABECALHO)
    df = pd.DataFrame(dados)
    df["protocolo"] = pd.to_numeric(df["protocolo"], errors="coerce")
    return df.sort_values("protocolo", ascending=False).reset_index(drop=True)


def atualizar_status(protocolo, status, observacao):
    aba = conectar_sheets()
    protocolos = aba.col_values(1)[1:]
    linhas = [i + 2 for i, v in enumerate(protocolos) if str(v).strip() == str(protocolo)]
    for linha in linhas:
        aba.update_cell(linha, 13, status)
        aba.update_cell(linha, 14, observacao.strip())


def gerar_link_whatsapp(protocolo, agora, nome, matricula, segmento,
                         filial, data_atestado, periodo, medico_crm, cid, arquivo_url):
    cid_linha = f"CID: {cid}\n" if cid.strip() else ""
    matricula_linha = f"Matrícula: {matricula}\n" if matricula.strip() else ""
    msg = (
        f"*📋 Novo Atestado Médico — #{protocolo}*\n"
        f"──────────────────\n"
        f"*Colaborador:* {nome}\n"
        f"{matricula_linha}"
        f"*Segmento:* {segmento}\n"
        f"*Filial:* {filial}\n"
        f"──────────────────\n"
        f"*Data do atestado:* {data_atestado}\n"
        f"*Período de afastamento:* {periodo}\n"
        f"*Médico / CRM:* {medico_crm}\n"
        f"{cid_linha}"
        f"──────────────────\n"
        f"*Arquivo:* {arquivo_url}\n"
        f"*Enviado em:* {agora}"
    )
    encoded = urllib.parse.quote(msg)
    return f"https://wa.me/{WHATSAPP_NUMERO}?text={encoded}"


def gerar_excel(df):
    output = BytesIO()
    df_export = df.copy()
    df_export.columns = [
        "Protocolo", "Data Envio", "Nome", "Matrícula",
        "Segmento", "Filial",
        "Data Atestado", "Período Afastamento",
        "Médico / CRM", "CID",
        "Arquivo Nome", "Arquivo URL",
        "Status", "Observação RH"
    ]
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_export.to_excel(writer, index=False, sheet_name="Atestados")
    output.seek(0)
    return output


# ──────────────────────────────────────────────
# INTERFACE
# ──────────────────────────────────────────────

st.set_page_config(page_title="Envio de Atestados", layout="wide")
st.title("📄 Envio de Atestados")

menu = st.sidebar.radio("Menu", ["Enviar Atestado", "Área do RH / SST"])

# ── ENVIAR ATESTADO ───────────────────────────
if menu == "Enviar Atestado":
    st.subheader("Nova Solicitação")

    col1, col2 = st.columns(2)
    with col1:
        nome = st.text_input("Nome completo do colaborador", placeholder="Ex.: João Silva")
        matricula = st.text_input("Matrícula (opcional)")
    with col2:
        segmento = st.selectbox("Segmento", [""] + list(FILIAIS_POR_SEGMENTO.keys()))

        if segmento == "OUTROS":
            filial = st.text_input("Setor / Área", placeholder="Ex.: ENGENHARIA, COMPRAS, RH")
        elif segmento:
            filial = st.selectbox("Filial", [""] + FILIAIS_POR_SEGMENTO[segmento])
        else:
            st.selectbox("Filial", ["Selecione o segmento primeiro"], disabled=True)
            filial = ""

    st.markdown("### Informações do atestado")

    col3, col4 = st.columns(2)
    with col3:
        data_atestado = st.date_input("Data do atestado", value=date.today())
        medico_crm = st.text_input("Médico / CRM", placeholder="Ex.: Dra. Ana / CRM 12345")
    with col4:
        tipo_periodo = st.radio("Tipo de afastamento", ["Dias", "Horas"], horizontal=True)
        if tipo_periodo == "Dias":
            qtd = st.number_input("Quantidade de dias", min_value=1, max_value=365, value=1)
            periodo = f"{int(qtd)} dia{'s' if qtd > 1 else ''}"
        else:
            qtd = st.number_input("Quantidade de horas", min_value=1, max_value=23, value=1)
            periodo = f"{int(qtd)} hora{'s' if qtd > 1 else ''}"

    cid = st.text_input("CID / Diagnóstico (opcional)", placeholder="Ex.: J00 – Rinofaringite aguda")

    st.markdown("### Arquivo do atestado")
    arquivo = st.file_uploader(
        "Anexe o atestado (PDF ou imagem)",
        type=["pdf", "jpg", "jpeg", "png"]
    )

    st.markdown("---")

    if st.button("Enviar atestado"):
        palavras_nome = [p for p in nome.strip().split() if p]
        erros = []
        if len(palavras_nome) < 2:
            erros.append("Informe o nome completo (nome e sobrenome).")
        if not segmento:
            erros.append("Selecione o segmento.")
        if not filial or (segmento == "OUTROS" and not filial.strip()):
            erros.append("Informe a filial / setor.")
        if not medico_crm.strip():
            erros.append("Informe o médico e CRM.")
        if arquivo is None:
            erros.append("Anexe o arquivo do atestado.")

        if erros:
            for e in erros:
                st.error(e)
        else:
            with st.spinner("Salvando atestado..."):
                mime_map = {
                    "pdf": "application/pdf",
                    "jpg": "image/jpeg",
                    "jpeg": "image/jpeg",
                    "png": "image/png"
                }
                ext = arquivo.name.split(".")[-1].lower()
                mime = mime_map.get(ext, "application/octet-stream")

                arquivo_url = upload_drive(arquivo.read(), arquivo.name, mime)

                protocolo, agora = salvar_atestado(
                    nome, matricula, segmento,
                    filial if segmento != "OUTROS" else filial.strip().upper(),
                    data_atestado.strftime("%d/%m/%Y"),
                    periodo, medico_crm, cid,
                    arquivo.name, arquivo_url
                )

            link_wa = gerar_link_whatsapp(
                protocolo, agora, nome,
                matricula, segmento,
                filial if segmento != "OUTROS" else filial.strip().upper(),
                data_atestado.strftime("%d/%m/%Y"),
                periodo, medico_crm, cid, arquivo_url
            )

            st.success(f"✅ Atestado enviado com sucesso! Protocolo **#{protocolo}**")

            st.markdown(
                f"""
                <div style="background:#f0fdf4; border:1px solid #bbf7d0; border-radius:10px; padding:1rem 1.25rem; margin-top:1rem;">
                <b>Resumo do envio</b><br><br>
                📋 <b>Protocolo:</b> #{protocolo}<br>
                👤 <b>Colaborador:</b> {nome}<br>
                🏬 <b>Filial:</b> {filial if segmento != 'OUTROS' else filial.strip().upper()} — {segmento}<br>
                📅 <b>Data do atestado:</b> {data_atestado.strftime('%d/%m/%Y')}<br>
                ⏱️ <b>Período:</b> {periodo}<br>
                🩺 <b>Médico / CRM:</b> {medico_crm}<br>
                {'🔖 <b>CID:</b> ' + cid + '<br>' if cid.strip() else ''}
                📎 <b>Arquivo:</b> <a href="{arquivo_url}" target="_blank">Visualizar no Drive</a>
                </div>
                """,
                unsafe_allow_html=True
            )

            st.markdown("### 📲 Notificar a Segurança do Trabalho")
            st.markdown(
                f'<a href="{link_wa}" target="_blank">'
                f'<button style="background:#25D366; color:white; border:none; padding:10px 20px; '
                f'border-radius:8px; font-size:15px; cursor:pointer;">💬 Enviar via WhatsApp</button>'
                f'</a>',
                unsafe_allow_html=True
            )
            st.caption("Clique no botão acima para abrir o WhatsApp já com a mensagem preenchida.")

# ── ÁREA DO RH / SST ──────────────────────────
elif menu == "Área do RH / SST":
    st.subheader("Área do RH / Segurança do Trabalho")

    senha = st.text_input("Senha de acesso", type="password")

    if senha == st.secrets.get("senha_rh", "rh123"):
        with st.spinner("Carregando atestados..."):
            df = carregar_atestados()

        col1, col2, col3 = st.columns(3)
        with col1:
            filtro_seg = st.selectbox("Segmento", ["TODOS"] + list(FILIAIS_POR_SEGMENTO.keys()))
        with col2:
            filtro_status = st.selectbox("Status", ["TODOS"] + STATUS)
        with col3:
            filtro_nome = st.text_input("Buscar por nome")

        col4, col5 = st.columns(2)
        with col4:
            data_ini = st.date_input("Data inicial", value=date.today())
        with col5:
            data_fim = st.date_input("Data final", value=date.today())

        df_f = df.copy()
        if filtro_seg != "TODOS":
            df_f = df_f[df_f["segmento"] == filtro_seg]
        if filtro_status != "TODOS":
            df_f = df_f[df_f["status"] == filtro_status]
        if filtro_nome.strip():
            df_f = df_f[df_f["nome"].str.contains(filtro_nome.strip(), case=False, na=False)]

        if not df_f.empty:
            df_f["_data"] = pd.to_datetime(df_f["data_atestado"], format="%d/%m/%Y", errors="coerce").dt.date
            df_f = df_f[(df_f["_data"] >= data_ini) & (df_f["_data"] <= data_fim)]
            df_f = df_f.drop(columns=["_data"])

        st.markdown(f"### Atestados ({len(df_f)} registro{'s' if len(df_f) != 1 else ''})")
        st.dataframe(df_f, use_container_width=True, hide_index=True)

        if not df_f.empty:
            excel = gerar_excel(df_f)
            st.download_button(
                "⬇️ Baixar em Excel",
                data=excel,
                file_name="atestados_filtrados.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        st.markdown("### Atualizar status")
        if df_f.empty:
            st.info("Nenhum atestado encontrado com os filtros selecionados.")
        else:
            protocolos = sorted(df_f["protocolo"].dropna().unique().tolist(), reverse=True)
            prot_sel = st.selectbox("Protocolo", protocolos)
            linha = df_f[df_f["protocolo"] == prot_sel].iloc[0]

            st.write(f"**Colaborador:** {linha['nome']}")
            st.write(f"**Filial:** {linha['filial']} — {linha['segmento']}")
            st.write(f"**Período:** {linha['periodo_afastamento']}")
            st.write(f"**Status atual:** {linha['status']}")
            if linha.get("arquivo_url"):
                st.markdown(f"📎 [Visualizar atestado no Drive]({linha['arquivo_url']})")

            novo_status = st.selectbox("Novo status", STATUS)
            observacao = st.text_area("Observação")

            if st.button("Salvar atualização"):
                with st.spinner("Salvando..."):
                    atualizar_status(prot_sel, novo_status, observacao)
                st.success("Status atualizado com sucesso!")
                st.rerun()

    elif senha:
        st.error("Senha incorreta.")
