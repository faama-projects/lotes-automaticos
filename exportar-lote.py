import pandas as pd
import pyodbc
import os
from dotenv import load_dotenv

load_dotenv()

# Conexão com SQL Server
def conectar_sql_server():
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={os.getenv('SQL_SERVER')};"
        f"DATABASE={os.getenv('SQL_DATABASE')};"
        f"UID={os.getenv('SQL_USER')};"
        f"PWD={os.getenv('SQL_PASSWORD')}"
    )

# Consulta SQL
def buscar_baixas(data_inicial, data_final):
    query = f"""
        SELECT
            l.lote AS Lote,
            c.nome AS Comprador,
            pr.parcela AS Parcela,
            cp.valor_juros AS Valor_Juros,
            cp.valor_parcela AS Valor_Parcela,
            (cp.valor_parcela + cp.valor_juros) AS Total,
            pr.amortizacao AS Valor_Base,
            cp.data_credito AS Data,
            cp.nosso_numero AS Documento,
            cp.tipo_baixa AS Tipo_Pagto
        FROM condominio.controle_pagto cp
        JOIN condominio.price pr ON pr.id = cp.id_price
        JOIN condominio.comprador_lote cl ON cl.id = pr.id_comprador_lote
        JOIN condominio.comprador c ON c.id = cl.id_comprador
        JOIN condominio.lote l ON l.id = cl.id_lote
        WHERE cp.data_credito BETWEEN '{data_inicial}' AND '{data_final}'
        AND cp.excluido = 0
        ORDER BY cp.data_credito
    """
    conn = conectar_sql_server()
    return pd.read_sql(query, conn)

# Lançamentos padrão (baixa)
def criar_lancamento_padrao(lote, comprador, parcela, valor_parcela, valor_base):
    historico = f"Pagto. Parcela - {parcela} - {comprador}"
    return [
        {"Conta": "1139080", "Sub-Conta": lote, "Fundo Operativo": "10", "Departamento": "8012", "Restrição": "0A", "Valor": -valor_base, "Aviso": "N", "Histórico": historico},
        {"Conta": "3181025", "Sub-Conta": "1", "Fundo Operativo": "10", "Departamento": "8012", "Restrição": "2", "Valor": -(valor_parcela - valor_base), "Aviso": "N", "Histórico": historico},
        {"Conta": "2164013", "Sub-Conta": "", "Fundo Operativo": "10", "Departamento": "8012", "Restrição": "0A", "Valor": valor_base, "Aviso": "N", "Histórico": historico},
        {"Conta": "3189005", "Sub-Conta": "", "Fundo Operativo": "10", "Departamento": "8012", "Restrição": "2", "Valor": -valor_base, "Aviso": "N", "Histórico": historico}
    ]

# Lançamento de recebimento bancário
def gerar_lancamento_bancario(data, valor_total, historico, conta_recebimento, subconta=""):
    return [
        {"Conta": conta_recebimento, "Sub-Conta": subconta, "Fundo Operativo": "10", "Departamento": "8012", "Restrição": "0A", "Valor": valor_total, "Aviso": "N", "Histórico": historico},
        {"Conta": "1112001", "Sub-Conta": subconta, "Fundo Operativo": "10", "Departamento": "8012", "Restrição": "0A", "Valor": -valor_total, "Aviso": "N", "Histórico": historico}
    ]

# Função principal
def main():
    data_inicial = input("Data inicial (YYYY-MM-DD): ")
    data_final = input("Data final (YYYY-MM-DD): ")
    conta_recebimento = input("Conta de recebimento bancário: ")
    subconta_recebimento = input("Subconta (opcional): ")

    df = buscar_baixas(data_inicial, data_final)

    bancarias = df[df["Tipo_Pagto"].isin(["A", "R"])]
    manuais = df[df["Tipo_Pagto"].isin(["M", "B"])]

    # === LANÇAMENTOS BANCÁRIOS ===
    lanc_bancarias = []
    for data_baixa, grupo in bancarias.groupby("Data"):
        total_dia = grupo["Total"].sum()
        historico = f"Recebimento bancário do dia {data_baixa.strftime('%d/%m/%Y')}"
        lanc_bancarias.extend(gerar_lancamento_bancario(data_baixa, total_dia, historico, conta_recebimento, subconta_recebimento))
        for _, row in grupo.iterrows():
            lanc_bancarias.extend(criar_lancamento_padrao(row.Lote, row.Comprador, row.Parcela, row.Valor_Parcela, row.Valor_Base))

    # === LANÇAMENTOS MANUAIS ===
    lanc_manuais = []
    for _, row in manuais.iterrows():
        historico = f"Recebimento manual - Parcela {row.Parcela} - {row.Comprador}"
        lanc_manuais.extend(gerar_lancamento_bancario(row.Data, row.Total, historico, conta_recebimento, subconta_recebimento))
        lanc_manuais.extend(criar_lancamento_padrao(row.Lote, row.Comprador, row.Parcela, row.Valor_Parcela, row.Valor_Base))

    # Exporta
    pd.DataFrame(lanc_bancarias).to_csv("lancamentos_bancaria.csv", index=False, header=False, sep=';')
    pd.DataFrame(lanc_manuais).to_csv("lancamentos_manual.csv", index=False, header=False, sep=';')

    print("\n✅ Lançamentos contábeis gerados com sucesso!")

if __name__ == "__main__":
    main()
