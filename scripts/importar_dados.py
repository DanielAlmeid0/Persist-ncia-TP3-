from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pymongo import ReplaceOne
from pymongo.errors import PyMongoError

ROOT_DIR = Path(__file__).resolve().parent.parent
ARQUIVO_PADRAO = ROOT_DIR / "data" / "TDI_MUNICIPIOS_2025.xlsx"

ANO_IMPORTACAO = 2025
TAMANHO_LOTE = 1000

URL_FONTE = (
    "https://www.gov.br/inep/pt-br/acesso-a-informacao/"
    "dados-abertos/indicadores-educacionais/"
    "taxas-de-distorcao-idade-serie"
)

NOMES_REGIOES = {
    1: "Norte",
    2: "Nordeste",
    3: "Sudeste",
    4: "Sul",
    5: "Centro-Oeste",
}

NOMES_UFS = {
    "11": "Rondônia",
    "12": "Acre",
    "13": "Amazonas",
    "14": "Roraima",
    "15": "Pará",
    "16": "Amapá",
    "17": "Tocantins",
    "21": "Maranhão",
    "22": "Piauí",
    "23": "Ceará",
    "24": "Rio Grande do Norte",
    "25": "Paraíba",
    "26": "Pernambuco",
    "27": "Alagoas",
    "28": "Sergipe",
    "29": "Bahia",
    "31": "Minas Gerais",
    "32": "Espírito Santo",
    "33": "Rio de Janeiro",
    "35": "São Paulo",
    "41": "Paraná",
    "42": "Santa Catarina",
    "43": "Rio Grande do Sul",
    "50": "Mato Grosso do Sul",
    "51": "Mato Grosso",
    "52": "Goiás",
    "53": "Distrito Federal",
}


def configurar_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


def carregar_planilha(caminho: Path) -> pd.DataFrame:
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")

    df = pd.read_excel(
        caminho,
        sheet_name="MUNICIPIO",
    )

    
    df.columns = [str(coluna).strip() for coluna in df.columns]

   
    df["Cod.IBGE"] = pd.to_numeric(
        df["Cod.IBGE"],
        errors="coerce",
    )

    df = df.dropna(subset=["Cod.IBGE"]).copy()

   
    df["Cod.IBGE"] = df["Cod.IBGE"].astype(int)
    df["Ano"] = pd.to_numeric(df["Ano"], errors="raise").astype(int)

    for coluna in [
        "Região",
        "UF",
        "Município",
        "Localização",
        "Dep. Administrativa",
    ]:
        df[coluna] = df[coluna].astype(str).str.strip()

  
    anos = set(df["Ano"].unique())

    if anos != {ANO_IMPORTACAO}:
        raise ValueError(
            f"Esperado apenas o ano {ANO_IMPORTACAO}, "
            f"mas foram encontrados: {anos}"
        )

    return df


def converter_numero(valor):
    if pd.isna(valor):
        return None

    return float(valor)


def criar_objeto_fundamental(linha):
    campos = {
        "total": "Total",
        "anos_iniciais": "Anos iniciais",
        "anos_finais": "Anos Finais",
        "ano_1": "1° Ano",
        "ano_2": "2° Ano",
        "ano_3": "3° Ano",
        "ano_4": "4° Ano",
        "ano_5": "5° Ano",
        "ano_6": "6° Ano",
        "ano_7": "7° Ano",
        "ano_8": "8° Ano",
        "ano_9": "9° Ano",
    }

    resultado = {}

    for campo, coluna in campos.items():
        valor = converter_numero(linha[coluna])

        if valor is not None:
            resultado[campo] = valor

    return resultado


def criar_objeto_medio(linha):
    campos = {
        "total": "Total.1",
        "serie_1": "1° Serie",
        "serie_2": "2° Serie",
        "serie_3": "3° Serie",
        "serie_4": "4° Serie",
    }

    resultado = {}

    for campo, coluna in campos.items():
        valor = converter_numero(linha[coluna])

        if valor is not None:
            resultado[campo] = valor

    return resultado

def criar_documentos(df):
    agora = datetime.now(timezone.utc)

    regioes = {}
    ufs = {}
    municipios = {}
    taxas = []

    for _, linha in df.iterrows():
        codigo = str(linha["Cod.IBGE"])
        uf_codigo = codigo[:2]
        regiao_codigo = int(codigo[0])

        ano = int(linha["Ano"])
        nome_regiao = NOMES_REGIOES[regiao_codigo]

        
        regioes[regiao_codigo] = {
            "codigo": regiao_codigo,
            "nome": nome_regiao,
            "criado_em": agora,
            "atualizado_em": agora,
        }

        
        ufs[uf_codigo] = {
            "codigo_ibge": uf_codigo,
            "sigla": linha["UF"],
            "nome": NOMES_UFS[uf_codigo],
            "regiao_codigo": regiao_codigo,
            "criado_em": agora,
            "atualizado_em": agora,
        }

        
        municipios[codigo] = {
            "codigo_ibge": int(codigo),
            "nome": linha["Município"],
            "uf_codigo_ibge": uf_codigo,
            "uf_sigla": linha["UF"],
            "regiao_nome": nome_regiao,
            "criado_em": agora,
            "atualizado_em": agora,
        }

        
        taxa = {
            "municipio_codigo_ibge": int(codigo),
            "ano_referencia": ano,
            "localizacao": linha["Localização"],
            "dependencia_administrativa": linha["Dep. Administrativa"],
            "ensino_fundamental": criar_objeto_fundamental(linha),
            "ensino_medio": criar_objeto_medio(linha),
            "fonte": {
                "orgao": "INEP",
                "arquivo": "TDI_MUNICIPIOS_2025.xlsx",
                "url": URL_FONTE,
            },
            "importado_em": agora,
            "atualizado_em": agora,
        }

        taxas.append(taxa)

    return (
        list(regioes.values()),
        list(ufs.values()),
        list(municipios.values()),
        taxas,
    )

def obter_banco():
    import sys

    caminho_raiz = str(ROOT_DIR)

    if caminho_raiz not in sys.path:
        sys.path.insert(0, caminho_raiz)

    from app.database import db

    return db


def criar_indices(db):
    db["regioes"].create_index("codigo", unique=True)
    db["ufs"].create_index("codigo_ibge", unique=True)
    db["municipios"].create_index("codigo_ibge", unique=True)

    db["taxas_tdi"].create_index(
        [
            ("municipio_codigo_ibge", 1),
            ("ano_referencia", 1),
            ("localizacao", 1),
            ("dependencia_administrativa", 1),
        ],
        unique=True,
    )

    db["taxas_tdi"].create_index("ano_referencia")
    db["taxas_tdi"].create_index("localizacao")
    db["taxas_tdi"].create_index("dependencia_administrativa")

    db["comparativos"].create_index("criado_em")


def substituir_documentos(colecao, documentos, campo_chave):
    if not documentos:
        return

    operacoes = [
        ReplaceOne(
            {campo_chave: documento[campo_chave]},
            documento,
            upsert=True,
        )
        for documento in documentos
    ]

    colecao.bulk_write(operacoes, ordered=False)


def recalcular_contadores(db):
    agora = datetime.now(timezone.utc)

    regioes = db["regioes"]
    ufs = db["ufs"]
    municipios = db["municipios"]
    taxas = db["taxas_tdi"]

    for regiao in regioes.find():
        codigo = regiao["codigo"]

        ufs_da_regiao = list(
            ufs.find({"regiao_codigo": codigo})
        )

        codigos_ufs = [
            uf["codigo_ibge"] for uf in ufs_da_regiao
        ]

        quantidade_municipios = municipios.count_documents(
            {"uf_codigo_ibge": {"$in": codigos_ufs}}
        )

        quantidade_registros = taxas.count_documents(
            {
                "municipio_codigo_ibge": {
                    "$in": [
                        municipio["codigo_ibge"]
                        for municipio in municipios.find(
                            {"uf_codigo_ibge": {"$in": codigos_ufs}},
                            {"codigo_ibge": 1},
                        )
                    ]
                }
            }
        )

        anos = taxas.distinct(
            "ano_referencia",
            {
                "municipio_codigo_ibge": {
                    "$in": [
                        municipio["codigo_ibge"]
                        for municipio in municipios.find(
                            {"uf_codigo_ibge": {"$in": codigos_ufs}},
                            {"codigo_ibge": 1},
                        )
                    ]
                }
            },
        )

        regioes.update_one(
            {"codigo": codigo},
            {
                "$set": {
                    "quantidade_ufs": len(ufs_da_regiao),
                    "quantidade_municipios": quantidade_municipios,
                    "quantidade_registros_tdi": quantidade_registros,
                    "anos_disponiveis": sorted(anos),
                    "atualizado_em": agora,
                }
            },
        )

    for uf in ufs.find():
        codigo = uf["codigo_ibge"]

        codigos_municipios = [
            municipio["codigo_ibge"]
            for municipio in municipios.find(
                {"uf_codigo_ibge": codigo},
                {"codigo_ibge": 1},
            )
        ]

        quantidade_registros = taxas.count_documents(
            {
                "municipio_codigo_ibge": {
                    "$in": codigos_municipios
                }
            }
        )

        anos = taxas.distinct(
            "ano_referencia",
            {
                "municipio_codigo_ibge": {
                    "$in": codigos_municipios
                }
            },
        )

        ufs.update_one(
            {"codigo_ibge": codigo},
            {
                "$set": {
                    "quantidade_municipios": len(codigos_municipios),
                    "quantidade_registros_tdi": quantidade_registros,
                    "anos_disponiveis": sorted(anos),
                    "atualizado_em": agora,
                }
            },
        )

    for municipio in municipios.find():
        codigo = municipio["codigo_ibge"]

        registros = list(
            taxas.find(
                {"municipio_codigo_ibge": codigo},
                {"ano_referencia": 1},
            )
        )

        municipios.update_one(
            {"codigo_ibge": codigo},
            {
                "$set": {
                    "quantidade_registros_tdi": len(registros),
                    "anos_disponiveis": sorted(
                        {registro["ano_referencia"] for registro in registros}
                    ),
                    "atualizado_em": agora,
                }
            },
        )

def executar_importacao(caminho, preview=False):
    logging.info("Lendo planilha: %s", caminho)

    df = carregar_planilha(caminho)

    logging.info("Planilha validada: %s linhas", len(df))

    regioes_docs, ufs_docs, municipios_docs, taxas_docs = (
        criar_documentos(df)
    )

    logging.info(
        "Serão preparados: %s regiões, %s UFs, "
        "%s municípios e %s taxas.",
        len(regioes_docs),
        len(ufs_docs),
        len(municipios_docs),
        len(taxas_docs),
    )

    if preview:
        logging.info(
            "Preview concluído; nenhuma alteração foi feita no MongoDB."
        )
        return

    db = obter_banco()

    criar_indices(db)

    substituir_documentos(
        db["regioes"], regioes_docs, "codigo"
    )

    substituir_documentos(
        db["ufs"], ufs_docs, "codigo_ibge"
    )

    substituir_documentos(
        db["municipios"], municipios_docs, "codigo_ibge"
    )

    # Remove os registros do ano que será reimportado.
    db["taxas_tdi"].delete_many(
        {"ano_referencia": ANO_IMPORTACAO}
    )

    for inicio in range(0, len(taxas_docs), TAMANHO_LOTE):
        lote = taxas_docs[inicio:inicio + TAMANHO_LOTE]

        db["taxas_tdi"].insert_many(
            lote,
            ordered=False,
        )

        logging.info(
            "Importadas %s de %s taxas.",
            min(inicio + TAMANHO_LOTE, len(taxas_docs)),
            len(taxas_docs),
        )

    recalcular_contadores(db)

    logging.info("Importação concluída com sucesso!")


def main():
    parser = argparse.ArgumentParser(
        description="Importação dos dados TDI do INEP para MongoDB."
    )

    parser.add_argument(
        "--arquivo",
        type=Path,
        default=ARQUIVO_PADRAO,
        help="Caminho da planilha Excel.",
    )

    parser.add_argument(
        "--preview",
        action="store_true",
        help="Valida e prepara os dados sem gravar no MongoDB.",
    )

    args = parser.parse_args()

    configurar_logging()

    try:
        executar_importacao(
            caminho=args.arquivo,
            preview=args.preview,
        )

    except (FileNotFoundError, ValueError, KeyError) as erro:
        logging.error("Erro nos dados: %s", erro)
        raise SystemExit(1)

    except PyMongoError as erro:
        logging.error("Erro no MongoDB: %s", erro)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
