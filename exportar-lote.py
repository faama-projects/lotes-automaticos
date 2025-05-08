import os
import pandas as pd
import pyodbc
import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from dotenv import load_dotenv
import json

load_dotenv()

PASTA_CONFIG = "ultima_pasta.json"

def conectar_sql_server():
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={os.getenv('SQL_SERVER')};"
        f"DATABASE={os.getenv('SQL_DATABASE')};"
        f"UID={os.getenv('SQL_USER')};"
        f"PWD={os.getenv('SQL_PASSWORD')}"
    )

def buscar_baixas(data_inicial, data_final):
    query = f"""
        SELECT
            l.lote AS Lote,
            c.nome AS Comprador,
            pr.parcela AS Parcela,
            cp.valor_juros AS Valor_Juros,
            cp.valor_parcela AS Valor_Parcela,
            (cp.valor_parcela + cp.valor_juros) AS Total,

            -- Subconsulta segura para buscar a 1ª amortização válida (> 0 e não nula)
            (SELECT TOP 1 pr2.amortizacao
            FROM condominio.price pr2
            WHERE pr2.id_comprador_lote = pr.id_comprador_lote
            AND pr2.amortizacao IS NOT NULL
            AND pr2.amortizacao > 0
            ORDER BY pr2.parcela ASC) AS Valor_Base,
            
            cp.data_credito AS Data,
            cp.nosso_numero AS Documento,
            cp.tipo_baixa AS Tipo_Pagto
        FROM condominio.controle_pagto cp
        JOIN condominio.price pr ON pr.id = cp.id_price
        JOIN condominio.comprador_lote cl ON cl.id = pr.id_comprador_lote
        JOIN condominio.comprador c ON c.id = cl.id_comprador
        JOIN condominio.lote l ON l.id = cl.id_lote
        WHERE 
            cp.data_credito BETWEEN '{data_inicial}' AND '{data_final}'
            AND cp.excluido = 0
        ORDER BY cp.data_credito, pr.parcela
    """
    conn = conectar_sql_server()
    return pd.read_sql(query, conn)

def criar_lancamento_padrao(lote, comprador, parcela, valor_parcela, valor_base):
    historico = f"Pagto. Parcela - {parcela} - {comprador}"
    return [
        {
            "Conta": "1139080", 
            "Sub-Conta": lote, 
            "Fundo Operativo": "10", 
            "Departamento": "8012", 
            "Restrição": "0A", 
            "Valor": -valor_base, 
            "Aviso": "N", 
            "Histórico": historico
        },
        {
            "Conta": "3181025", 
            "Sub-Conta": "1", 
            "Fundo Operativo": "10", 
            "Departamento": "8012", 
            "Restrição": "2", 
            "Valor": -(valor_parcela - valor_base), 
            "Aviso": "N", 
            "Histórico": historico
        },
        {
            "Conta": "2164013", 
            "Sub-Conta": "", 
            "Fundo Operativo": "10", 
            "Departamento": "8012", 
            "Restrição": "0A", 
            "Valor": valor_base, 
            "Aviso": "N", 
            "Histórico": historico
        },
        {
            "Conta": "3189005", 
            
            "Sub-Conta": "", 
            "Fundo Operativo": "10", 
            "Departamento": "8012", 
            "Restrição": "2", 
            "Valor": -valor_base, 
            "Aviso": "N", 
            "Histórico": historico
        }
    ]

def gerar_lancamento_bancario(valor, historico, conta_recebimento, subconta=""):
    return [{
        "Conta": conta_recebimento,
        "Sub-Conta": subconta,
        "Fundo Operativo": "10",
        "Departamento": "8012",
        "Restrição": "0A",
        "Valor": valor,
        "Aviso": "N",
        "Histórico": historico
    }]

def exportar_com_lote(nome_arquivo, numero_lote, df, pasta_destino):
    caminho = os.path.join(pasta_destino, nome_arquivo)

    primeira_linha = pd.DataFrame([[numero_lote] + [''] * (len(df.columns) - 1)], columns=df.columns)
    df_final = pd.concat([primeira_linha, df], ignore_index=True)

    df_final.to_csv(
        caminho,
        index=False,
        header=False,
        sep=';',
        encoding='windows-1252',   # igual ao Excel padrão no Brasil
        lineterminator='\r\n'     # quebra de linha padrão Windows
    )

def salvar_pasta_usada(pasta):
    with open(PASTA_CONFIG, 'w') as f:
        json.dump({"ultima_pasta": pasta}, f)

def carregar_pasta_usada():
    if os.path.exists(PASTA_CONFIG):
        with open(PASTA_CONFIG, 'r') as f:
            return json.load(f).get("ultima_pasta", "")
    return ""

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Gerador de Lançamentos Contábeis")
        self.root.geometry("1440x600")
        self.root.resizable(True, True)

        self.df_bancaria = None
        self.df_manual = None
        self.pasta_destino = carregar_pasta_usada()

        form_frame = tk.Frame(root)
        form_frame.grid(row=0, column=0, sticky="nw", padx=10, pady=10)

        preview_frame = tk.Frame(root)
        preview_frame.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=10, pady=10)

        tk.Label(form_frame, text="Data Inicial (YYYY-MM-DD)").grid(row=0, column=0, sticky="w")
        self.data_inicial = tk.Entry(form_frame)
        self.data_inicial.grid(row=0, column=1, sticky="we")

        tk.Label(form_frame, text="Data Final (YYYY-MM-DD)").grid(row=1, column=0, sticky="w")
        self.data_final = tk.Entry(form_frame)
        self.data_final.grid(row=1, column=1, sticky="we")

        tk.Label(form_frame, text="Conta Contábil").grid(row=2, column=0, sticky="w")
        self.conta = tk.Entry(form_frame)
        self.conta.grid(row=2, column=1, sticky="we")

        tk.Label(form_frame, text="Subconta (Conta Bancária)").grid(row=3, column=0, sticky="w")
        self.subconta = tk.Entry(form_frame)
        self.subconta.grid(row=3, column=1, sticky="we")

        self.btn_pasta = tk.Button(form_frame, text="Selecionar Pasta", command=self.selecionar_pasta)
        self.btn_pasta.grid(row=4, column=0, columnspan=2, pady=5)

        self.btn_buscar = tk.Button(form_frame, text="Buscar e Mostrar Preview", command=self.buscar_dados)
        self.btn_buscar.grid(row=5, column=0, columnspan=2, pady=5)

        self.btn_exportar_b = tk.Button(form_frame, text="Exportar Bancários", state=tk.DISABLED, command=self.exportar_bancarios)
        self.btn_exportar_b.grid(row=6, column=0, pady=5)

        self.btn_exportar_m = tk.Button(form_frame, text="Exportar Manuais", state=tk.DISABLED, command=self.exportar_manuais)
        self.btn_exportar_m.grid(row=6, column=1, pady=5)

        self.btn_limpar = tk.Button(form_frame, text="Limpar Previews", command=self.limpar)
        self.btn_limpar.grid(row=7, column=0, columnspan=2, pady=5)

        # Preview - Bancários
        tk.Label(preview_frame, text="Preview - Bancários").pack(anchor="w")
        frame_b = tk.Frame(preview_frame)
        frame_b.pack(fill="x")
        self.tree_bancario = ttk.Treeview(frame_b, height=10)
        self.tree_bancario.pack(side="left", fill="x", expand=True)
        scroll_b = ttk.Scrollbar(frame_b, orient="vertical", command=self.tree_bancario.yview)
        scroll_b.pack(side="right", fill="y")
        self.tree_bancario.configure(yscrollcommand=scroll_b.set)

        # Preview - Manuais
        tk.Label(preview_frame, text="Preview - Manuais").pack(anchor="w", pady=(10, 0))
        frame_m = tk.Frame(preview_frame)
        frame_m.pack(fill="x")
        self.tree_manual = ttk.Treeview(frame_m, height=10)
        self.tree_manual.pack(side="left", fill="x", expand=True)
        scroll_m = ttk.Scrollbar(frame_m, orient="vertical", command=self.tree_manual.yview)
        scroll_m.pack(side="right", fill="y")
        self.tree_manual.configure(yscrollcommand=scroll_m.set)

    def selecionar_pasta(self):
        pasta = filedialog.askdirectory(title="Selecione a pasta de destino", initialdir=self.pasta_destino)
        if pasta:
            self.pasta_destino = pasta
            salvar_pasta_usada(pasta)

    def buscar_dados(self):
        try:
            data_ini = self.data_inicial.get()
            data_fim = self.data_final.get()
            df = buscar_baixas(data_ini, data_fim)
            self.df_bancaria = self.processar_bancarios(df[df["Tipo_Pagto"].isin(["A", "B"])])
            self.df_manual = self.processar_manuais(df[df["Tipo_Pagto"].isin(["M"])])
            self.mostrar_preview(self.df_bancaria, self.tree_bancario)
            self.mostrar_preview(self.df_manual, self.tree_manual)
            self.btn_exportar_b.config(state=tk.NORMAL)
            self.btn_exportar_m.config(state=tk.NORMAL)
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao buscar dados: {e}")

    def processar_bancarios(self, df):
        conta = self.conta.get()
        subconta = self.subconta.get()
        lancamentos = []
        for data_baixa, grupo in df.groupby("Data"):
            total_dia = 0
            baixas_do_dia = []
            for _, row in grupo.iterrows():
                valor_parcela = int(round(row.Valor_Parcela * 100))
                valor_base = int(round(row.Valor_Base * 100))
                total_linha = int(round(row.Total * 100))
                total_dia += total_linha
                baixas_do_dia.extend(criar_lancamento_padrao(row.Lote, row.Comprador, row.Parcela, valor_parcela, valor_base))
            historico = f"{data_baixa.strftime('%d/%m/%Y')} - LIQUIDAÇÃO DE COBRANÇA"
            lancamentos.extend(gerar_lancamento_bancario(total_dia, historico, conta, subconta))
            lancamentos.extend(baixas_do_dia)
        return pd.DataFrame([l for l in lancamentos if l["Valor"] != 0])

    def processar_manuais(self, df):
        conta = self.conta.get()
        subconta = self.subconta.get()
        lancamentos = []
        for _, row in df.iterrows():
            valor_total = int(round(row.Total * 100))
            valor_parcela = int(round(row.Valor_Parcela * 100))
            valor_base = int(round(row.Valor_Base * 100))
            historico = f"{row.Data.strftime('%d/%m/%Y')} - TRANSF. PIX REM: - {row.Comprador}"
            lancamentos.extend(gerar_lancamento_bancario(-valor_total, historico, conta, subconta))
            lancamentos.extend(criar_lancamento_padrao(row.Lote, row.Comprador, row.Parcela, valor_parcela, valor_base))
        return pd.DataFrame([l for l in lancamentos if l["Valor"] != 0])

    def mostrar_preview(self, df, tree):
        tree.delete(*tree.get_children())
        tree["columns"] = list(df.columns)
        tree["show"] = "headings"
        for col in df.columns:
            tree.heading(col, text=col)
            if col == "Conta":
                tree.column(col, width=100, anchor='w', stretch=False)
            elif col == "Sub-Conta":
                tree.column(col, width=100, anchor='w', stretch=False)
            elif col == "Fundo Operativo":
                tree.column(col, width=100, anchor='w', stretch=False)
            elif col == "Departamento":
                tree.column(col, width=100, anchor='w', stretch=False)
            elif col == "Restrição":
                tree.column(col, width=80, anchor='w', stretch=False)
            elif col == "Valor":
                tree.column(col, width=100, anchor='w', stretch=False)
            elif col == "Aviso":
                tree.column(col, width=80, anchor='w', stretch=False)
            elif col == "Histórico":
                tree.column(col, width=400, anchor='w', stretch=False)
            else:
                tree.column(col, width=120, anchor='w', stretch=False)
        for _, row in df.iterrows():
            tree.insert("", "end", values=list(row))

    def exportar_bancarios(self):
        if not self.df_bancaria.empty and self.pasta_destino:
            exportar_com_lote("lancamentos_bancaria.csv", "5124", self.df_bancaria, self.pasta_destino)
            messagebox.showinfo("Sucesso", "Lote bancário exportado!")

    def exportar_manuais(self):
        if not self.df_manual.empty and self.pasta_destino:
            exportar_com_lote("lancamentos_manual.csv", "5124", self.df_manual, self.pasta_destino)
            messagebox.showinfo("Sucesso", "Lote manual exportado!")

    def limpar(self):
        self.tree_bancario.delete(*self.tree_bancario.get_children())
        self.tree_manual.delete(*self.tree_manual.get_children())
        self.df_bancaria = None
        self.df_manual = None
        self.btn_exportar_b.config(state=tk.DISABLED)
        self.btn_exportar_m.config(state=tk.DISABLED)

if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1080x600")  # tamanho fixo
    app = App(root)
    root.mainloop()