import os
import pandas as pd
import pymssql
import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from dotenv import load_dotenv
import json
from decimal import Decimal, ROUND_HALF_UP

# Carrega as variáveis de ambiente do arquivo .env
load_dotenv()

# --- Constantes de Configuração ---
PASTA_CONFIG = "ultima_pasta.json"
NUMERO_LOTE_EXPORTACAO = "5124"

# Contas Contábeis
CONTA_CLIENTES_LOTEAMENTO = "1139080"
CONTA_RECEITA_JUROS_FINANCEIROS = "3181025"
CONTA_CAIXA_OU_BANCO = "2164013" 
CONTA_TRANSFERENCIA_RECEITA = "3189005"

# Parâmetros Contábeis
FUNDO_OPERATIVO_PADRAO = "10"
DEPARTAMENTO_PADRAO = "8012"
RESTRICAO_GERAL = "0A"
RESTRICAO_ESPECIFICA = "2"
AVISO_LANCAMENTO = "False"

# --- Funções de Banco de Dados e Processamento ---

def conectar_sql_server():
    """Cria e retorna uma conexão com o banco de dados SQL Server usando pymssql."""
    return pymssql.connect(
        server=os.getenv('SQL_SERVER'),
        user=os.getenv('SQL_USER'),
        password=os.getenv('SQL_PASSWORD'),
        database=os.getenv('SQL_DATABASE')
    )

def buscar_baixas(data_inicial, data_final):
    """
    Busca os dados de baixas no banco de dados, incluindo um identificador
    para parcelas intercaladas.
    """
    query = """
        SELECT
            l.lote AS Lote,
            c.nome AS Comprador,
            ISNULL(p.parcela, i.parcela) AS Parcela,
            cp.valor_parcela AS Valor_Parcela,
            cp.valor_juros AS Valor_Juros,
            ISNULL(cp.valor_parcela, 0) + ISNULL(cp.valor_juros, 0) AS Total,
            (SELECT TOP 1 p2.amortizacao
             FROM condominio.price p2
             WHERE p2.id_comprador_lote = cl.id
             AND p2.amortizacao IS NOT NULL
             AND p2.amortizacao > 0
             ORDER BY p2.parcela ASC) AS Valor_Base,
            cp.data_credito AS Data,
            cp.tipo_baixa AS Tipo_Pagto,
            cp.intercalado_id AS ID_Intercalado
        FROM condominio.controle_pagto AS cp
        LEFT JOIN condominio.price AS p ON cp.id_price = p.id
        LEFT JOIN condominio.intercalado AS i ON cp.intercalado_id = i.id
        LEFT JOIN condominio.plano_pagto AS pp ON i.plano_pagto_id = pp.id
        LEFT JOIN condominio.comprador_lote AS cl ON p.id_comprador_lote = cl.id OR pp.id_comprador_lote = cl.id
        LEFT JOIN condominio.comprador AS c ON cl.id_comprador = c.id
        LEFT JOIN condominio.lote AS l ON cl.id_lote = l.id
        WHERE 
            cp.data_credito BETWEEN %s AND %s
            AND (p.parcela_quitada = 1 OR i.pago = 1)
        ORDER BY cp.data_credito
    """
    conn = None 
    try:
        conn = conectar_sql_server()
        df = pd.read_sql(query, conn, params=[data_inicial, data_final])
        return df
    finally:
        if conn:
            conn.close() 

def criar_lancamento_padrao(lote, comprador, parcela, valor_parcela, valor_base, is_intercalada):
    """Cria a estrutura de lançamento padrão, com histórico dinâmico."""
    if is_intercalada:
        historico = f"Pagto. Intercalada - {int(parcela)} - {comprador}"
    else:
        historico = f"Pagto. Parcela - {int(parcela)} - {comprador}"
    return [
        {
            "Conta": CONTA_CLIENTES_LOTEAMENTO, "Sub-Conta": lote, "Fundo Operativo": FUNDO_OPERATIVO_PADRAO,
            "Departamento": DEPARTAMENTO_PADRAO, "Restrição": RESTRICAO_GERAL, "Valor": -valor_base,
            "Aviso": AVISO_LANCAMENTO, "Histórico": historico
        },
        {
            "Conta": CONTA_RECEITA_JUROS_FINANCEIROS, "Sub-Conta": "1", "Fundo Operativo": FUNDO_OPERATIVO_PADRAO,
            "Departamento": DEPARTAMENTO_PADRAO, "Restrição": RESTRICAO_ESPECIFICA, "Valor": -(valor_parcela - valor_base),
            "Aviso": AVISO_LANCAMENTO, "Histórico": historico
        },
        {
            "Conta": CONTA_CAIXA_OU_BANCO, "Sub-Conta": "", "Fundo Operativo": FUNDO_OPERATIVO_PADRAO,
            "Departamento": DEPARTAMENTO_PADRAO, "Restrição": RESTRICAO_GERAL, "Valor": valor_base,
            "Aviso": AVISO_LANCAMENTO, "Histórico": historico
        },
        {
            "Conta": CONTA_TRANSFERENCIA_RECEITA, "Sub-Conta": "", "Fundo Operativo": FUNDO_OPERATIVO_PADRAO,
            "Departamento": DEPARTAMENTO_PADRAO, "Restrição": RESTRICAO_ESPECIFICA, "Valor": -valor_base,
            "Aviso": AVISO_LANCAMENTO, "Histórico": historico
        }
    ]

def gerar_lancamento_bancario(valor, historico, conta_recebimento, subconta=""):
    """Cria o lançamento de contrapartida bancária."""
    return [{
        "Conta": conta_recebimento, "Sub-Conta": subconta, "Fundo Operativo": FUNDO_OPERATIVO_PADRAO,
        "Departamento": DEPARTAMENTO_PADRAO, "Restrição": RESTRICAO_GERAL, "Valor": valor,
        "Aviso": AVISO_LANCAMENTO, "Histórico": historico
    }]

def exportar_com_lote(nome_arquivo, numero_lote, df, pasta_destino):
    """Exporta o DataFrame para CSV com uma linha de lote no cabeçalho."""
    caminho = os.path.join(pasta_destino, nome_arquivo)
    primeira_linha = pd.DataFrame([[numero_lote] + [''] * (len(df.columns) - 1)], columns=df.columns)
    df_final = pd.concat([primeira_linha, df], ignore_index=True)
    df_final.to_csv(
        caminho, index=False, header=False, sep=';',
        encoding='windows-1252', lineterminator='\r\n'
    )

def salvar_pasta_usada(pasta):
    """Salva a última pasta selecionada em um arquivo JSON."""
    with open(PASTA_CONFIG, 'w') as f:
        json.dump({"ultima_pasta": pasta}, f)

def carregar_pasta_usada():
    """Carrega a última pasta usada do arquivo JSON, se existir."""
    if os.path.exists(PASTA_CONFIG):
        with open(PASTA_CONFIG, 'r') as f:
            return json.load(f).get("ultima_pasta", "")
    return ""

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Gerador de Lançamentos Contábeis")
        
        self.df_bancaria = None
        self.df_manual = None
        self.pasta_destino = carregar_pasta_usada()

        # --- Layout ---
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        form_frame = tk.Frame(root)
        form_frame.grid(row=0, column=0, sticky="nw", padx=10, pady=10)

        preview_frame = tk.Frame(root)
        preview_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=10)
        preview_frame.columnconfigure(0, weight=1)
        preview_frame.rowconfigure(1, weight=1)
        preview_frame.rowconfigure(3, weight=1)
        
        # --- Widgets do Formulário ---
        tk.Label(form_frame, text="Data Inicial (YYYY-MM-DD)").grid(row=0, column=0, sticky="w")
        self.data_inicial = tk.Entry(form_frame)
        self.data_inicial.grid(row=0, column=1, sticky="we", pady=2)

        tk.Label(form_frame, text="Data Final (YYYY-MM-DD)").grid(row=1, column=0, sticky="w")
        self.data_final = tk.Entry(form_frame)
        self.data_final.grid(row=1, column=1, sticky="we", pady=2)

        tk.Label(form_frame, text="Conta Contábil").grid(row=2, column=0, sticky="w")
        self.conta = tk.Entry(form_frame)
        self.conta.grid(row=2, column=1, sticky="we", pady=2)

        tk.Label(form_frame, text="Subconta (Conta Bancária)").grid(row=3, column=0, sticky="w")
        self.subconta = tk.Entry(form_frame)
        self.subconta.grid(row=3, column=1, sticky="we", pady=2)

        self.btn_pasta = tk.Button(form_frame, text="Selecionar Pasta", command=self.selecionar_pasta)
        self.btn_pasta.grid(row=4, column=0, columnspan=2, pady=5, sticky="we")

        self.btn_buscar = tk.Button(form_frame, text="Buscar e Mostrar Preview", command=self.buscar_dados)
        self.btn_buscar.grid(row=5, column=0, columnspan=2, pady=5, sticky="we")

        self.btn_exportar_b = tk.Button(form_frame, text="Exportar Bancários", state=tk.DISABLED, command=self.exportar_bancarios)
        self.btn_exportar_b.grid(row=6, column=0, pady=5, sticky="we")
        
        self.btn_exportar_m = tk.Button(form_frame, text="Exportar Manuais", state=tk.DISABLED, command=self.exportar_manuais)
        self.btn_exportar_m.grid(row=6, column=1, pady=5, sticky="we")

        self.btn_exportar_tudo = tk.Button(form_frame, text="Exportar Tudo (Unificado)", state=tk.DISABLED, command=self.exportar_tudo)
        self.btn_exportar_tudo.grid(row=7, column=0, columnspan=2, pady=5, sticky="we")

        self.btn_limpar = tk.Button(form_frame, text="Limpar Previews", command=self.limpar)
        self.btn_limpar.grid(row=8, column=0, columnspan=2, pady=5, sticky="we")

        # --- Widgets do Preview ---
        tk.Label(preview_frame, text="Preview - Lançamentos Bancários").grid(row=0, column=0, sticky="w")
        frame_b = tk.Frame(preview_frame)
        frame_b.grid(row=1, column=0, sticky="nsew")
        frame_b.columnconfigure(0, weight=1)
        frame_b.rowconfigure(0, weight=1)
        self.tree_bancario = ttk.Treeview(frame_b, height=10)
        self.tree_bancario.grid(row=0, column=0, sticky="nsew")
        scroll_b = ttk.Scrollbar(frame_b, orient="vertical", command=self.tree_bancario.yview)
        scroll_b.grid(row=0, column=1, sticky="ns")
        self.tree_bancario.configure(yscrollcommand=scroll_b.set)

        tk.Label(preview_frame, text="Preview - Lançamentos Manuais").grid(row=2, column=0, sticky="w", pady=(10, 0))
        frame_m = tk.Frame(preview_frame)
        frame_m.grid(row=3, column=0, sticky="nsew")
        frame_m.columnconfigure(0, weight=1)
        frame_m.rowconfigure(0, weight=1)
        self.tree_manual = ttk.Treeview(frame_m, height=10)
        self.tree_manual.grid(row=0, column=0, sticky="nsew")
        scroll_m = ttk.Scrollbar(frame_m, orient="vertical", command=self.tree_manual.yview)
        scroll_m.grid(row=0, column=1, sticky="ns")
        self.tree_manual.configure(yscrollcommand=scroll_m.set)

    def selecionar_pasta(self):
        pasta = filedialog.askdirectory(title="Selecione a pasta de destino", initialdir=self.pasta_destino)
        if pasta:
            self.pasta_destino = pasta
            salvar_pasta_usada(pasta)
            messagebox.showinfo("Pasta Selecionada", f"Os arquivos serão salvos em:\n{pasta}")

    def buscar_dados(self):
        try:
            self.root.config(cursor="watch")
            self.root.update()
            
            data_ini = self.data_inicial.get()
            data_fim = self.data_final.get()
            if not data_ini or not data_fim:
                messagebox.showwarning("Aviso", "Por favor, preencha as datas inicial e final.")
                return

            df = buscar_baixas(data_ini, data_fim)
            df.fillna(0, inplace=True)

            self.df_bancaria = self.processar_bancarios(df[df["Tipo_Pagto"].isin(["A", "B", "R"])])
            self.df_manual = self.processar_manuais(df[df["Tipo_Pagto"] == "M"])
            
            # Adiciona a coluna ID_Intercalado também ao df_bancaria para consistência
            if not self.df_bancaria.empty:
                bancaria_ids = df.loc[df["Tipo_Pagto"].isin(["A", "B", "R"]), ["ID_Intercalado"]].iloc[[0]] # Pega um ID representativo
                if not bancaria_ids.empty:
                    self.df_bancaria['ID_Intercalado'] = bancaria_ids.iloc[0]['ID_Intercalado']

            self.mostrar_preview(self.df_bancaria, self.tree_bancario)
            self.mostrar_preview(self.df_manual, self.tree_manual)
            
            self.btn_exportar_b.config(state=tk.NORMAL if not self.df_bancaria.empty else tk.DISABLED)
            self.btn_exportar_m.config(state=tk.NORMAL if not self.df_manual.empty else tk.DISABLED)
            
            if not self.df_bancaria.empty or not self.df_manual.empty:
                self.btn_exportar_tudo.config(state=tk.NORMAL)

        except Exception as e:
            messagebox.showerror("Erro", f"Ocorreu um erro ao buscar os dados:\n{e}")
        finally:
            self.root.config(cursor="")

    def processar_bancarios(self, df):
        if df.empty:
            return pd.DataFrame()
        conta = self.conta.get()
        subconta = self.subconta.get()
        lancamentos = []
        for data_baixa, grupo in df.groupby("Data"):
            total_dia = Decimal("0.00")
            baixas_do_dia = []
            for _, row in grupo.iterrows():
                valor_parcela = Decimal(str(row.Valor_Parcela)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                total_linha = Decimal(str(row.Total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                is_intercalada = row.ID_Intercalado > 0
                if is_intercalada:
                    valor_base = valor_parcela
                else:
                    valor_base = Decimal(str(row.Valor_Base)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                total_dia += total_linha
                baixas_do_dia.extend(criar_lancamento_padrao(row.Lote, row.Comprador, row.Parcela, valor_parcela, valor_base, is_intercalada))
            historico = f"{data_baixa.strftime('%d/%m/%Y')} - LIQUIDAÇÃO DE COBRANÇA"
            lancamentos.extend(gerar_lancamento_bancario(total_dia, historico, conta, subconta))
            lancamentos.extend(baixas_do_dia)
        df_final = pd.DataFrame([l for l in lancamentos if l["Valor"] != 0])
        if not df_final.empty:
            df_final["Valor"] = df_final["Valor"].apply(lambda x: float(x))
        return df_final

    def processar_manuais(self, df):
        if df.empty:
            return pd.DataFrame()
        conta = self.conta.get()
        subconta = self.subconta.get()
        lancamentos = []
        for _, row in df.iterrows():
            total_linha = Decimal(str(row.Total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            valor_parcela = Decimal(str(row.Valor_Parcela)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            is_intercalada = row.ID_Intercalado > 0
            if is_intercalada:
                valor_base = valor_parcela
            else:
                valor_base = Decimal(str(row.Valor_Base)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            historico = f"{row.Data.strftime('%d/%m/%Y')} - TRANSF. PIX REM: - {row.Comprador}"
            lancamentos.extend(gerar_lancamento_bancario(-total_linha, historico, conta, subconta))
            lancamentos.extend(criar_lancamento_padrao(row.Lote, row.Comprador, row.Parcela, valor_parcela, valor_base, is_intercalada))
        df_result = pd.DataFrame([l for l in lancamentos if l["Valor"] != 0])
        if not df_result.empty:
            df_result["Valor"] = df_result["Valor"].apply(lambda x: float(x))
            df_result['ID_Intercalado'] = df['ID_Intercalado'].iloc[0] if not df.empty else 0
        return df_result

    def mostrar_preview(self, df, tree):
        tree.delete(*tree.get_children())
        if df is None or df.empty: return

        display_cols = [col for col in df.columns if col not in ['ID_Intercalado']]
        tree["columns"] = display_cols
        tree["show"] = "headings"
        for col in display_cols:
            tree.heading(col, text=col)
            if col == "Histórico":
                tree.column(col, width=350, anchor='w')
            elif col in ["Conta", "Sub-Conta", "Valor"]:
                tree.column(col, width=100, anchor='w')
            else:
                tree.column(col, width=80, anchor='w', stretch=False)
                
        for _, row in df.iterrows():
            display_values = [row[col] for col in display_cols]
            tree.insert("", "end", values=display_values)

    def exportar_tudo(self):
        if not self.pasta_destino:
            messagebox.showwarning("Aviso", "Nenhuma pasta de destino foi selecionada.")
            return

        df_b = self.df_bancaria if self.df_bancaria is not None else pd.DataFrame()
        df_m = self.df_manual if self.df_manual is not None else pd.DataFrame()

        if df_b.empty and df_m.empty:
            messagebox.showwarning("Aviso", "Não há dados para exportar.")
            return

        try:
            # Concatena os dois DataFrames na ordem correta, sem ordenar
            df_unificado = pd.concat([df_b, df_m], ignore_index=True)
            
            df_to_export = df_unificado.drop(columns=['ID_Intercalado'], errors='ignore')
            
            exportar_com_lote("lancamentos_unificados.csv", NUMERO_LOTE_EXPORTACAO, df_to_export, self.pasta_destino)
            messagebox.showinfo("Sucesso", "Arquivo 'lancamentos_unificados.csv' exportado!")
        except Exception as e:
            messagebox.showerror("Erro de Exportação", f"Não foi possível salvar o arquivo unificado:\n{e}")

    def exportar_bancarios(self):
        if self.df_bancaria is not None and not self.df_bancaria.empty and self.pasta_destino:
            try:
                df_to_export = self.df_bancaria.drop(columns=['ID_Intercalado'], errors='ignore')
                exportar_com_lote("lancamentos_bancarios.csv", NUMERO_LOTE_EXPORTACAO, df_to_export, self.pasta_destino)
                messagebox.showinfo("Sucesso", "Arquivo 'lancamentos_bancarios.csv' exportado!")
            except Exception as e:
                messagebox.showerror("Erro de Exportação", f"Não foi possível salvar o arquivo:\n{e}")
        else:
            messagebox.showwarning("Aviso", "Não há dados de lançamento bancário para exportar ou nenhuma pasta foi selecionada.")

    def exportar_manuais(self):
        if self.df_manual is not None and not self.df_manual.empty and self.pasta_destino:
            try:
                df_to_export = self.df_manual.drop(columns=['ID_Intercalado'], errors='ignore')
                exportar_com_lote("lancamentos_manuais.csv", NUMERO_LOTE_EXPORTACAO, df_to_export, self.pasta_destino)
                messagebox.showinfo("Sucesso", "Arquivo 'lancamentos_manuais.csv' exportado!")
            except Exception as e:
                messagebox.showerror("Erro de Exportação", f"Não foi possível salvar o arquivo:\n{e}")
        else:
            messagebox.showwarning("Aviso", "Não há dados de lançamento manual para exportar ou nenhuma pasta foi selecionada.")

    def limpar(self):
        self.tree_bancario.delete(*self.tree_bancario.get_children())
        self.tree_manual.delete(*self.tree_manual.get_children())
        self.df_bancaria = None
        self.df_manual = None
        self.btn_exportar_b.config(state=tk.DISABLED)
        self.btn_exportar_m.config(state=tk.DISABLED)
        self.btn_exportar_tudo.config(state=tk.DISABLED)

if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1440x700")
    root.minsize(1024, 600)
    app = App(root)
    root.mainloop()