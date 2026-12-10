
from typing import Any

from pydantic import BaseModel

from app.database import db
from app.routers.agregacoes import (
    CHAVE_REGIAO,
    CHAVE_UF,
    estatisticas,
    montar_filtros_base,
    pipeline_media,
    pipeline_ranking,
)
from app.routers.consultas import CAMPOS_INDICADOR

OBSERVACAO_MEDIA = (
    "Média simples entre municípios, sem ponderar por matrículas "
    "(a planilha não traz o número de alunos)."
)

NOMES_INDICADOR = {
    "fundamental_total": "do ensino fundamental",
    "anos_iniciais": "dos anos iniciais do fundamental",
    "anos_finais": "dos anos finais do fundamental",
    "medio_total": "do ensino médio",
}

ROTULOS = {
    "Rural": {"sujeito": "a zona rural", "em": "na zona rural"},
    "Urbana": {"sujeito": "a zona urbana", "em": "na zona urbana"},
    "Pública": {"sujeito": "a rede pública", "em": "na rede pública"},
    "Privada": {"sujeito": "a rede privada", "em": "na rede privada"},
}

SERIES = [(f"ensino_fundamental.ano_{n}", f"{n}º ano") for n in range(1, 10)] + [
    (f"ensino_medio.serie_{n}", f"{n}ª série do médio") for n in range(1, 5)
]

CATALOGO = [
    {
        "id": "regioes",
        "pergunta": "Qual região tem a maior distorção idade-série?",
        "caminho": "/analises/regioes",
    },
    {
        "id": "ufs",
        "pergunta": "Quais UFs têm as maiores e as menores distorções?",
        "caminho": "/analises/ufs",
    },
    {
        "id": "urbana-rural",
        "pergunta": "A distorção é maior na zona rural ou na urbana?",
        "caminho": "/analises/urbana-rural",
    },
    {
        "id": "publica-privada",
        "pergunta": "A rede privada tem menos distorção que a pública?",
        "caminho": "/analises/publica-privada",
    },
    {
        "id": "series",
        "pergunta": (
            "Como a distorção varia do 1º ano do fundamental ao ensino médio?"
        ),
        "caminho": "/analises/series",
    },
    {
        "id": "maiores-menores",
        "pergunta": "Quais municípios têm as maiores e as menores taxas?",
        "caminho": "/analises/maiores-menores",
    },
]

class SemDadosError(Exception):
    pass


class ItemCatalogo(BaseModel):
    id: str
    pergunta: str
    caminho: str

class Analise(BaseModel):
    id: str
    pergunta: str
    filtro: dict[str, Any]
    conclusao: str
    tabela: list[dict[str, Any]]
    destaques: dict[str, Any] = {}
    observacoes: list[str]

def pct(valor: float) -> str:
    return f"{valor:.2f}".replace(".", ",") + "%"

def pp(valor: float) -> str:
    return f"{abs(valor):.2f}".replace(".", ",") + " p.p."

def no_na(rotulo: str) -> str:
    return ("na " if "série" in rotulo else "no ") + rotulo

def media(valores: list[float]) -> float:
    return sum(valores) / len(valores)

def obter_valor(documento: dict, campo: str):
    valor = documento

    for parte in campo.split("."):
        valor = valor[parte]

    return valor

def ano_efetivo(ano_referencia: int | None) -> int:
    if ano_referencia is not None:
        return ano_referencia

    taxa = db["taxas_tdi"].find_one(
        {},
        {"ano_referencia": 1},
        sort=[("ano_referencia", -1)],
    )

    if taxa is None:
        raise SemDadosError("Nenhuma taxa foi importada ainda.")

    return taxa["ano_referencia"]

def descrever_filtro(indicador, ano, localizacao, dependencia) -> dict:
    return {
        "indicador": indicador,
        "ano_referencia": ano,
        "localizacao": localizacao,
        "dependencia_administrativa": dependencia,
    }

def media_nacional(campo: str, filtros: list[dict]) -> tuple[float, int]:
    resultado = list(
        db["taxas_tdi"].aggregate(
            [
                {"$match": {"$and": filtros}},
                {
                    "$group": {
                        "_id": None,
                        "media": {"$avg": f"${campo}"},
                        "quantidade_municipios": {"$sum": 1},
                    }
                },
            ]
        )
    )

    if not resultado:
        raise SemDadosError("Nenhum dado encontrado para esse recorte.")

    return round(resultado[0]["media"], 2), resultado[0]["quantidade_municipios"]

def pares_por_municipio(
    campo: str,
    filtros: list[dict],
    campo_categoria: str,
    categoria_a: str,
    categoria_b: str,
) -> tuple[dict, list[tuple[float, float]]]:
    documentos = db["taxas_tdi"].find(
        {"$and": filtros + [{campo_categoria: {"$in": [categoria_a, categoria_b]}}]},
        {"municipio_codigo_ibge": 1, campo_categoria: 1, campo: 1},
    )

    por_municipio = {}
    todos = {categoria_a: [], categoria_b: []}

    for documento in documentos:
        categoria = documento[campo_categoria]
        valor = obter_valor(documento, campo)

        por_municipio.setdefault(documento["municipio_codigo_ibge"], {})[
            categoria
        ] = valor
        todos[categoria].append(valor)

    pares = [
        (valores[categoria_a], valores[categoria_b])
        for valores in por_municipio.values()
        if categoria_a in valores and categoria_b in valores
    ]

    return todos, pares

def analisar_regioes(indicador, ano_referencia, localizacao, dependencia) -> Analise:
    campo = CAMPOS_INDICADOR[indicador]
    ano = ano_efetivo(ano_referencia)

    filtros = montar_filtros_base(campo, ano, localizacao, dependencia, None)
    linhas = list(
        db["taxas_tdi"].aggregate(pipeline_media(campo, filtros, CHAVE_REGIAO))
    )

    if not linhas:
        raise SemDadosError("Nenhum dado encontrado para esse recorte.")

    nacional, total = media_nacional(campo, filtros)

    nomes = {
        str(regiao["codigo"]): regiao["nome"]
        for regiao in db["regioes"].find(
            {"codigo": {"$in": [int(linha["codigo"]) for linha in linhas]}},
            {"codigo": 1, "nome": 1},
        )
    }

    tabela = [
        {
            "posicao": posicao,
            "regiao": nomes.get(linha["codigo"], linha["codigo"]),
            "media": linha["media"],
            "diferenca_para_media_nacional": round(linha["media"] - nacional, 2),
            "minimo": linha["minimo"],
            "maximo": linha["maximo"],
            "quantidade_municipios": linha["quantidade_municipios"],
        }
        for posicao, linha in enumerate(linhas, start=1)
    ]

    maior, menor = tabela[0], tabela[-1]

    conclusao = (
        f"A região {maior['regiao']} tem a maior taxa média "
        f"{NOMES_INDICADOR[indicador]} ({pct(maior['media'])}), "
        f"{pp(maior['diferenca_para_media_nacional'])} acima da média "
        f"nacional ({pct(nacional)}). A menor é a região {menor['regiao']} "
        f"({pct(menor['media'])})."
    )

    return Analise(
        id="regioes",
        pergunta="Qual região tem a maior distorção idade-série?",
        filtro=descrever_filtro(indicador, ano, localizacao, dependencia),
        conclusao=conclusao,
        tabela=tabela,
        destaques={"media_nacional": nacional, "municipios_considerados": total},
        observacoes=[OBSERVACAO_MEDIA],
    )

def analisar_ufs(
    indicador, ano_referencia, localizacao, dependencia, limite
) -> Analise:
    campo = CAMPOS_INDICADOR[indicador]
    ano = ano_efetivo(ano_referencia)

    filtros = montar_filtros_base(campo, ano, localizacao, dependencia, None)
    linhas = list(
        db["taxas_tdi"].aggregate(pipeline_media(campo, filtros, CHAVE_UF))
    )

    if not linhas:
        raise SemDadosError("Nenhum dado encontrado para esse recorte.")

    nacional, total = media_nacional(campo, filtros)

    siglas = {
        uf["codigo_ibge"]: uf
        for uf in db["ufs"].find(
            {"codigo_ibge": {"$in": [linha["codigo"] for linha in linhas]}},
            {"codigo_ibge": 1, "sigla": 1, "nome": 1},
        )
    }

    tabela = [
        {
            "posicao": posicao,
            "uf": siglas.get(linha["codigo"], {}).get("sigla", linha["codigo"]),
            "nome": siglas.get(linha["codigo"], {}).get("nome"),
            "media": linha["media"],
            "diferenca_para_media_nacional": round(linha["media"] - nacional, 2),
            "quantidade_municipios": linha["quantidade_municipios"],
        }
        for posicao, linha in enumerate(linhas, start=1)
    ]

    limite = min(limite, len(tabela))
    maiores = [linha["uf"] for linha in tabela[:limite]]
    menores = [linha["uf"] for linha in tabela[-limite:]][::-1]

    conclusao = (
        f"As UFs com maior taxa média {NOMES_INDICADOR[indicador]} são "
        f"{', '.join(maiores)} (a primeira com {pct(tabela[0]['media'])}); "
        f"as menores são {', '.join(menores)} "
        f"(a última com {pct(tabela[-1]['media'])}). "
        f"Média nacional: {pct(nacional)}."
    )

    return Analise(
        id="ufs",
        pergunta="Quais UFs têm as maiores e as menores distorções?",
        filtro=descrever_filtro(indicador, ano, localizacao, dependencia),
        conclusao=conclusao,
        tabela=tabela,
        destaques={
            "maiores": maiores,
            "menores": menores,
            "media_nacional": nacional,
            "municipios_considerados": total,
        },
        observacoes=[OBSERVACAO_MEDIA],
    )

def comparar_duas_categorias(
    id_analise: str,
    pergunta: str,
    campo: str,
    filtros: list[dict],
    filtro_descrito: dict,
    campo_categoria: str,
    categoria_a: str,
    categoria_b: str,
) -> Analise:
    todos, pares = pares_por_municipio(
        campo, filtros, campo_categoria, categoria_a, categoria_b
    )

    if not todos[categoria_a] and not todos[categoria_b]:
        raise SemDadosError("Nenhum dado encontrado para esse recorte.")

    tabela = [
        {
            "categoria": categoria,
            "media": round(media(todos[categoria]), 2) if todos[categoria] else None,
            "quantidade_municipios": len(todos[categoria]),
        }
        for categoria in (categoria_a, categoria_b)
    ]

    destaques = {"municipios_com_os_dois_grupos": len(pares)}
    sujeito_a, sujeito_b = (
        ROTULOS[categoria_a]["sujeito"],
        ROTULOS[categoria_b]["sujeito"],
    )
    em_a, em_b = ROTULOS[categoria_a]["em"], ROTULOS[categoria_b]["em"]

    if pares:
        media_a = round(media([a for a, _ in pares]), 2)
        media_b = round(media([b for _, b in pares]), 2)
        diferenca = round(media_a - media_b, 2)
        a_maior = round(100 * sum(1 for a, b in pares if a > b) / len(pares), 1)
        b_maior = round(100 * sum(1 for a, b in pares if b > a) / len(pares), 1)

        destaques.update(
            {
                f"media_{categoria_a}_nos_pareados": media_a,
                f"media_{categoria_b}_nos_pareados": media_b,
                "diferenca_em_pontos_percentuais": diferenca,
                f"percentual_onde_{categoria_a}_e_maior": a_maior,
                f"percentual_onde_{categoria_b}_e_maior": b_maior,
            }
        )

        if diferenca > 0:
            comparacao = f"tem taxa {pp(diferenca)} maior que {sujeito_b}"
        elif diferenca < 0:
            comparacao = f"tem taxa {pp(diferenca)} menor que {sujeito_b}"
        else:
            comparacao = f"tem a mesma taxa que {sujeito_b}"

        conclusao = (
            f"Entre os {len(pares)} municípios que têm os dois grupos, a taxa "
            f"média é {pct(media_a)} {em_a} e {pct(media_b)} {em_b}: "
            f"{sujeito_a} {comparacao}. Em "
            f"{str(a_maior).replace('.', ',')}% desses municípios {sujeito_a} "
            f"supera {sujeito_b}."
        )
    else:
        conclusao = "Nenhum município tem os dois grupos nesse recorte."

    return Analise(
        id=id_analise,
        pergunta=pergunta,
        filtro=filtro_descrito,
        conclusao=conclusao,
        tabela=tabela,
        destaques=destaques,
        observacoes=[
            OBSERVACAO_MEDIA,
            (
                "A comparação da conclusão usa só os municípios que têm os dois "
                f"grupos ({len(pares)}). A tabela traz a média de todos os que "
                "têm cada grupo, e as quantidades podem ser diferentes."
            ),
        ],
    )

def analisar_urbana_rural(indicador, ano_referencia, dependencia) -> Analise:
    campo = CAMPOS_INDICADOR[indicador]
    ano = ano_efetivo(ano_referencia)

    filtros = montar_filtros_base(campo, ano, None, dependencia, None)

    return comparar_duas_categorias(
        "urbana-rural",
        "A distorção é maior na zona rural ou na urbana?",
        campo,
        filtros,
        descrever_filtro(indicador, ano, "Rural x Urbana", dependencia),
        "localizacao",
        "Rural",
        "Urbana",
    )

def analisar_publica_privada(indicador, ano_referencia, localizacao) -> Analise:
    campo = CAMPOS_INDICADOR[indicador]
    ano = ano_efetivo(ano_referencia)

    filtros = montar_filtros_base(campo, ano, localizacao, None, None)

    return comparar_duas_categorias(
        "publica-privada",
        "A rede privada tem menos distorção que a pública?",
        campo,
        filtros,
        descrever_filtro(indicador, ano, localizacao, "Pública x Privada"),
        "dependencia_administrativa",
        "Pública",
        "Privada",
    )

def analisar_series(ano_referencia, localizacao, dependencia) -> Analise:
    ano = ano_efetivo(ano_referencia)

    tabela = []

    for campo, rotulo in SERIES:
        filtros = montar_filtros_base(campo, ano, localizacao, dependencia, None)

        resultado = list(
            db["taxas_tdi"].aggregate(
                [
                    {"$match": {"$and": filtros}},
                    {"$group": {"_id": None, **estatisticas(campo)}},
                ]
            )
        )

        if not resultado:
            continue

        tabela.append(
            {
                "serie": rotulo,
                "etapa": "Fundamental" if "fundamental" in campo else "Médio",
                "media": round(resultado[0]["media"], 2),
                "quantidade_municipios": resultado[0]["quantidade_municipios"],
            }
        )

    if not tabela:
        raise SemDadosError("Nenhum dado encontrado para esse recorte.")

    por_serie = {linha["serie"]: linha for linha in tabela}

    cobertura_minima = 0.1 * max(linha["quantidade_municipios"] for linha in tabela)
    confiaveis = [
        linha for linha in tabela
        if linha["quantidade_municipios"] >= cobertura_minima
    ]
    pouca_cobertura = [
        linha for linha in tabela
        if linha["quantidade_municipios"] < cobertura_minima
    ]

    maior = max(confiaveis, key=lambda linha: linha["media"])
    menor = min(confiaveis, key=lambda linha: linha["media"])

    destaques = {
        "serie_com_maior_taxa": maior["serie"],
        "serie_com_menor_taxa": menor["serie"],
        "series_com_pouca_cobertura": [linha["serie"] for linha in pouca_cobertura],
    }

    partes = []

    if "1º ano" in por_serie and "9º ano" in por_serie:
        variacao = round(por_serie["9º ano"]["media"] - por_serie["1º ano"]["media"], 2)
        destaques["variacao_do_1o_ao_9o_ano"] = variacao
        partes.append(
            f"No fundamental, a taxa média vai de {pct(por_serie['1º ano']['media'])} "
            f"no 1º ano a {pct(por_serie['9º ano']['media'])} no 9º ano "
            f"({pp(variacao)} {'a mais' if variacao >= 0 else 'a menos'})"
        )

    if "1ª série do médio" in por_serie and "3ª série do médio" in por_serie:
        partes.append(
            f"no médio, de {pct(por_serie['1ª série do médio']['media'])} na 1ª série "
            f"a {pct(por_serie['3ª série do médio']['media'])} na 3ª"
        )

    conclusao = (
        "; ".join(partes) + ". " if partes else ""
    ) + (
        f"A maior taxa média está {no_na(maior['serie'])} ({pct(maior['media'])}) "
        f"e a menor {no_na(menor['serie'])} ({pct(menor['media'])})."
    )

    observacoes = [
        OBSERVACAO_MEDIA,
        (
            "Cada série é medida no mesmo ano; a análise não acompanha a mesma "
            "turma ao longo do tempo."
        ),
    ]

    for linha in pouca_cobertura:
        observacoes.append(
            f"{linha['serie'].capitalize()}: só {linha['quantidade_municipios']} "
            f"município(s) têm dado ({pct(linha['media'])}); ficou fora da "
            "escolha da maior e da menor taxa."
        )

    return Analise(
        id="series",
        pergunta="Como a distorção varia do 1º ano do fundamental ao ensino médio?",
        filtro={
            "ano_referencia": ano,
            "localizacao": localizacao,
            "dependencia_administrativa": dependencia,
        },
        conclusao=conclusao,
        tabela=tabela,
        destaques=destaques,
        observacoes=observacoes,
    )

def analisar_maiores_menores(
    indicador, ano_referencia, localizacao, dependencia, limite
) -> Analise:
    campo = CAMPOS_INDICADOR[indicador]
    ano = ano_efetivo(ano_referencia)

    filtros = montar_filtros_base(campo, ano, localizacao, dependencia, None)

    grupos = {
        ordem: list(
            db["taxas_tdi"].aggregate(pipeline_ranking(campo, filtros, ordem, limite))
        )
        for ordem in ("maiores", "menores")
    }

    if not grupos["maiores"]:
        raise SemDadosError("Nenhum dado encontrado para esse recorte.")

    codigos = {
        linha["codigo_ibge"] for linhas in grupos.values() for linha in linhas
    }
    municipios = {
        municipio["codigo_ibge"]: municipio
        for municipio in db["municipios"].find(
            {"codigo_ibge": {"$in": list(codigos)}},
            {"codigo_ibge": 1, "nome": 1, "uf_sigla": 1},
        )
    }

    tabela = []

    for ordem, linhas in grupos.items():
        for posicao, linha in enumerate(linhas, start=1):
            municipio = municipios.get(linha["codigo_ibge"], {})
            tabela.append(
                {
                    "grupo": ordem,
                    "posicao": posicao,
                    "codigo_ibge": linha["codigo_ibge"],
                    "nome": municipio.get("nome"),
                    "uf_sigla": municipio.get("uf_sigla"),
                    "valor": linha["valor"],
                }
            )

    topo = grupos["maiores"][0]
    base = grupos["menores"][0]
    empatados_base = db["taxas_tdi"].count_documents(
        {"$and": filtros + [{campo: base["valor"]}]}
    )

    def descrever(linha):
        municipio = municipios.get(linha["codigo_ibge"], {})
        return (
            f"{municipio.get('nome')}/{municipio.get('uf_sigla')} "
            f"({pct(linha['valor'])})"
        )

    conclusao = (
        f"A maior taxa {NOMES_INDICADOR[indicador]} é a de {descrever(topo)}; "
        f"a menor é a de {descrever(base)}. "
        f"{empatados_base} município(s) têm exatamente a menor taxa."
    )

    return Analise(
        id="maiores-menores",
        pergunta="Quais municípios têm as maiores e as menores taxas?",
        filtro=descrever_filtro(indicador, ano, localizacao, dependencia),
        conclusao=conclusao,
        tabela=tabela,
        destaques={
            "municipios_empatados_na_menor_taxa": empatados_base,
            "maior_valor": topo["valor"],
            "menor_valor": base["valor"],
        },
        observacoes=[
            "Nome de município não é único: use o código IBGE e a UF.",
            (
                "Em caso de empate, aparece primeiro o município de menor "
                "código IBGE."
            ),
            (
                "Taxas muito altas ou muito baixas podem vir de municípios com "
                "poucos alunos naquele recorte."
            ),
        ],
    )
