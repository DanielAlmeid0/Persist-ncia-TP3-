
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from app.database import db
from app.models.schemas import (
    DependenciaAdministrativa,
    IndicadorComparativo,
    Localizacao,
)
from app.routers.consultas import CAMPOS_INDICADOR, normalizar_siglas


router = APIRouter(prefix="/agregacoes", tags=["agregacoes"])


OBSERVACAO = (
    "Média simples entre municípios, sem ponderar por matrículas "
    "(a planilha não traz o número de alunos)."
)


CHAVE_UF = {"$substrCP": [{"$toString": "$municipio_codigo_ibge"}, 0, 2]}
CHAVE_REGIAO = {"$substrCP": [{"$toString": "$municipio_codigo_ibge"}, 0, 1]}




class CabecalhoAgregacao(BaseModel):
    indicador: str
    ano_referencia: int
    localizacao: str | None = None
    dependencia_administrativa: str | None = None
    observacao: str = OBSERVACAO


class ItemMedia(BaseModel):
    codigo: str
    nome: str | None = None
    sigla: str | None = None
    media: float
    minimo: float
    maximo: float
    quantidade_municipios: int


class RespostaMedia(CabecalhoAgregacao):
    resultados: list[ItemMedia]


class ItemRanking(BaseModel):
    posicao: int
    codigo_ibge: int
    nome: str | None = None
    uf_sigla: str | None = None
    valor: float


class RespostaRanking(CabecalhoAgregacao):
    resultados: list[ItemRanking]


class ItemComparacao(BaseModel):
    categoria: str
    media: float
    minimo: float
    maximo: float
    quantidade_municipios: int


class RespostaComparacao(CabecalhoAgregacao):
    resultados: list[ItemComparacao]



def montar_filtros_base(
    campo: str,
    ano_referencia: int,
    localizacao: str | None,
    dependencia: str | None,
    codigos_municipios: list[int] | None,
) -> list[dict]:
    """Condições do $match. Localização e dependência são sempre fixas."""
    filtros = [
        {"ano_referencia": ano_referencia},
        {campo: {"$exists": True}},
    ]

    if localizacao is not None:
        filtros.append({"localizacao": localizacao})

    if dependencia is not None:
        filtros.append({"dependencia_administrativa": dependencia})

    if codigos_municipios is not None:
        filtros.append({"municipio_codigo_ibge": {"$in": codigos_municipios}})

    return filtros


def estatisticas(campo: str) -> dict:
    return {
        "media": {"$avg": f"${campo}"},
        "minimo": {"$min": f"${campo}"},
        "maximo": {"$max": f"${campo}"},
        "quantidade_municipios": {"$sum": 1},
    }


def pipeline_media(campo: str, filtros: list[dict], chave: dict) -> list[dict]:
    """Média, mínimo, máximo e contagem por grupo (UF ou região)."""
    return [
        {"$match": {"$and": filtros}},
        {"$group": {"_id": chave, **estatisticas(campo)}},
        {"$sort": {"media": -1, "_id": 1}},
        {
            "$project": {
                "_id": 0,
                "codigo": "$_id",
                "media": {"$round": ["$media", 2]},
                "minimo": 1,
                "maximo": 1,
                "quantidade_municipios": 1,
            }
        },
    ]


def pipeline_ranking(
    campo: str,
    filtros: list[dict],
    ordem: str,
    limite: int,
) -> list[dict]:
    sentido = -1 if ordem == "maiores" else 1

    return [
        {"$match": {"$and": filtros}},
        # Desempate pelo código IBGE, para o ranking ser sempre o mesmo.
        {"$sort": {campo: sentido, "municipio_codigo_ibge": 1}},
        {"$limit": limite},
        {
            "$project": {
                "_id": 0,
                "codigo_ibge": "$municipio_codigo_ibge",
                "valor": f"${campo}",
            }
        },
    ]


def pipeline_comparacao(
    campo: str,
    filtros: list[dict],
    campo_categoria: str,
    categorias: list[str],
) -> list[dict]:
    """Compara categorias que não se sobrepõem, com o resto fixo."""
    return [
        {
            "$match": {
                "$and": filtros + [{campo_categoria: {"$in": categorias}}]
            }
        },
        {"$group": {"_id": f"${campo_categoria}", **estatisticas(campo)}},
        {"$sort": {"_id": 1}},
        {
            "$project": {
                "_id": 0,
                "categoria": "$_id",
                "media": {"$round": ["$media", 2]},
                "minimo": 1,
                "maximo": 1,
                "quantidade_municipios": 1,
            }
        },
    ]



def resolver_ano(ano_referencia: int | None) -> int:
    """Se nenhum ano for informado, usa o mais recente importado."""
    if ano_referencia is not None:
        return ano_referencia

    taxa = db["taxas_tdi"].find_one(
        {},
        {"ano_referencia": 1},
        sort=[("ano_referencia", -1)],
    )

    if taxa is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhuma taxa foi importada ainda.",
        )

    return taxa["ano_referencia"]


def codigos_das_ufs(ufs: list[str] | None) -> list[int] | None:
    if not ufs:
        return None

    siglas = normalizar_siglas(ufs)

    return db["municipios"].distinct(
        "codigo_ibge",
        {"uf_sigla": {"$in": siglas}},
    )


def montar_itens_media(
    linhas: list[dict],
    nomes: dict,
) -> list[ItemMedia]:
    itens = []

    for linha in linhas:
        dados = nomes.get(linha["codigo"], {})

        itens.append(
            ItemMedia(
                codigo=linha["codigo"],
                nome=dados.get("nome"),
                sigla=dados.get("sigla"),
                media=linha["media"],
                minimo=linha["minimo"],
                maximo=linha["maximo"],
                quantidade_municipios=linha["quantidade_municipios"],
            )
        )

    return itens



@router.get("/media-por-uf", response_model=RespostaMedia)
def media_por_uf(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
):
    """
    Média do TDI por UF, da maior para a menor.
    Combinação fixa de Localização e Dependência (padrão Total/Total).
    """
    campo = CAMPOS_INDICADOR[indicador]
    ano = resolver_ano(ano_referencia)

    filtros = montar_filtros_base(
        campo, ano, localizacao, dependencia_administrativa, None
    )
    linhas = list(
        db["taxas_tdi"].aggregate(pipeline_media(campo, filtros, CHAVE_UF))
    )

    nomes = {
        uf["codigo_ibge"]: uf
        for uf in db["ufs"].find(
            {"codigo_ibge": {"$in": [linha["codigo"] for linha in linhas]}},
            {"codigo_ibge": 1, "sigla": 1, "nome": 1},
        )
    }

    return RespostaMedia(
        indicador=indicador,
        ano_referencia=ano,
        localizacao=localizacao,
        dependencia_administrativa=dependencia_administrativa,
        resultados=montar_itens_media(linhas, nomes),
    )


@router.get("/media-por-regiao", response_model=RespostaMedia)
def media_por_regiao(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
):
    """
    Média do TDI por região, da maior para a menor.
    Combinação fixa de Localização e Dependência (padrão Total/Total).
    """
    campo = CAMPOS_INDICADOR[indicador]
    ano = resolver_ano(ano_referencia)

    filtros = montar_filtros_base(
        campo, ano, localizacao, dependencia_administrativa, None
    )
    linhas = list(
        db["taxas_tdi"].aggregate(pipeline_media(campo, filtros, CHAVE_REGIAO))
    )

    nomes = {
        str(regiao["codigo"]): regiao
        for regiao in db["regioes"].find(
            {"codigo": {"$in": [int(linha["codigo"]) for linha in linhas]}},
            {"codigo": 1, "nome": 1},
        )
    }

    return RespostaMedia(
        indicador=indicador,
        ano_referencia=ano,
        localizacao=localizacao,
        dependencia_administrativa=dependencia_administrativa,
        resultados=montar_itens_media(linhas, nomes),
    )


@router.get("/ranking-municipios", response_model=RespostaRanking)
def ranking_municipios(
    indicador: IndicadorComparativo = "fundamental_total",
    ordem: Literal["maiores", "menores"] = "maiores",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
    ufs: list[str] | None = Query(
        default=None,
        description="Restringe a uma ou mais UFs. Ex.: ufs=CE&ufs=PE",
    ),
    limite: int = Query(default=10, ge=1, le=100),
):
    """
    Ranking dos municípios pelo indicador. O nome do município não é único:
    cada item traz codigo_ibge e uf_sigla.
    """
    campo = CAMPOS_INDICADOR[indicador]
    ano = resolver_ano(ano_referencia)

    filtros = montar_filtros_base(
        campo,
        ano,
        localizacao,
        dependencia_administrativa,
        codigos_das_ufs(ufs),
    )
    linhas = list(
        db["taxas_tdi"].aggregate(
            pipeline_ranking(campo, filtros, ordem, limite)
        )
    )

    municipios = {
        municipio["codigo_ibge"]: municipio
        for municipio in db["municipios"].find(
            {"codigo_ibge": {"$in": [linha["codigo_ibge"] for linha in linhas]}},
            {"codigo_ibge": 1, "nome": 1, "uf_sigla": 1},
        )
    }

    resultados = []

    for posicao, linha in enumerate(linhas, start=1):
        municipio = municipios.get(linha["codigo_ibge"], {})

        resultados.append(
            ItemRanking(
                posicao=posicao,
                codigo_ibge=linha["codigo_ibge"],
                nome=municipio.get("nome"),
                uf_sigla=municipio.get("uf_sigla"),
                valor=linha["valor"],
            )
        )

    return RespostaRanking(
        indicador=indicador,
        ano_referencia=ano,
        localizacao=localizacao,
        dependencia_administrativa=dependencia_administrativa,
        resultados=resultados,
    )


@router.get("/urbana-rural", response_model=RespostaComparacao)
def comparar_urbana_rural(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    dependencia_administrativa: DependenciaAdministrativa = "Total",
    ufs: list[str] | None = Query(
        default=None,
        description="Restringe a uma ou mais UFs. Ex.: ufs=CE&ufs=PE",
    ),
):
    campo = CAMPOS_INDICADOR[indicador]
    ano = resolver_ano(ano_referencia)

    filtros = montar_filtros_base(
        campo,
        ano,
        None,
        dependencia_administrativa,
        codigos_das_ufs(ufs),
    )
    linhas = list(
        db["taxas_tdi"].aggregate(
            pipeline_comparacao(
                campo, filtros, "localizacao", ["Urbana", "Rural"]
            )
        )
    )

    return RespostaComparacao(
        indicador=indicador,
        ano_referencia=ano,
        dependencia_administrativa=dependencia_administrativa,
        resultados=[ItemComparacao(**linha) for linha in linhas],
    )


@router.get("/publica-privada", response_model=RespostaComparacao)
def comparar_publica_privada(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    detalhar_publica: bool = Query(
        default=False,
        description=(
            "Se verdadeiro, separa a rede pública em Federal, Estadual e "
            "Municipal (em vez de Pública), ao lado da Privada."
        ),
    ),
    ufs: list[str] | None = Query(
        default=None,
        description="Restringe a uma ou mais UFs. Ex.: ufs=CE&ufs=PE",
    ),
):
    """
    Compara a rede pública com a privada, com a localização fixa (padrão
    Total). A categoria Pública já soma Federal, Estadual e Municipal, então
    ela nunca aparece junto das suas componentes.
    Só entram municípios que têm a categoria naquele recorte.
    """
    campo = CAMPOS_INDICADOR[indicador]
    ano = resolver_ano(ano_referencia)

    if detalhar_publica:
        categorias = ["Federal", "Estadual", "Municipal", "Privada"]
    else:
        categorias = ["Pública", "Privada"]

    filtros = montar_filtros_base(
        campo,
        ano,
        localizacao,
        None,
        codigos_das_ufs(ufs),
    )
    linhas = list(
        db["taxas_tdi"].aggregate(
            pipeline_comparacao(
                campo, filtros, "dependencia_administrativa", categorias
            )
        )
    )

    return RespostaComparacao(
        indicador=indicador,
        ano_referencia=ano,
        localizacao=localizacao,
        resultados=[ItemComparacao(**linha) for linha in linhas],
    )