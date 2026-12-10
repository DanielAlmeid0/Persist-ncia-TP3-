
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from app.database import db
from app.models.schemas import (
    DependenciaAdministrativa,
    IndicadorComparativo,
    Localizacao,
)
from app.routers.agregacoes import (
    CabecalhoAgregacao,
    codigos_das_ufs,
    estatisticas,
    montar_filtros_base,
    resolver_ano,
)
from app.routers.consultas import CAMPOS_INDICADOR

router = APIRouter(prefix="/estatisticas", tags=["estatisticas"])

COLECOES = ("regioes", "ufs", "municipios", "taxas_tdi", "comparativos")

class ConsistenciaContadores(BaseModel):
    registros_em_taxas_tdi: int
    soma_registros_nos_municipios: int
    consistente: bool

class RespostaContagens(BaseModel):
    colecoes: dict[str, int]
    taxas_por_ano: dict[str, int]
    consistencia_contadores: ConsistenciaContadores

class ItemMunicipiosPorUF(BaseModel):
    uf_sigla: str
    nome: str | None = None
    quantidade_municipios: int
    total_registros_tdi: int

class RespostaMunicipiosPorUF(BaseModel):
    total_municipios: int
    resultados: list[ItemMunicipiosPorUF]

class MunicipioValor(BaseModel):
    codigo_ibge: int
    nome: str | None = None
    uf_sigla: str | None = None
    valor: float

class GrupoExtremo(BaseModel):
    valor: float
    quantidade_municipios: int
    amostra: list[MunicipioValor]

class ResumoIndicador(CabecalhoAgregacao):
    quantidade_municipios: int
    media: float
    minimo: float
    maximo: float
    com_maior_valor: GrupoExtremo
    com_menor_valor: GrupoExtremo

def pipeline_resumo(campo: str, filtros: list[dict]) -> list[dict]:
    return [
        {"$match": {"$and": filtros}},
        {"$group": {"_id": None, **estatisticas(campo)}},
        {
            "$project": {
                "_id": 0,
                "quantidade_municipios": 1,
                "media": {"$round": ["$media", 2]},
                "minimo": 1,
                "maximo": 1,
            }
        },
    ]

def pipeline_municipios_por_uf() -> list[dict]:
    return [
        {
            "$group": {
                "_id": "$uf_sigla",
                "quantidade_municipios": {"$sum": 1},
                "total_registros_tdi": {"$sum": "$quantidade_registros_tdi"},
            }
        },
        {"$sort": {"quantidade_municipios": -1, "_id": 1}},
        {
            "$project": {
                "_id": 0,
                "uf_sigla": "$_id",
                "quantidade_municipios": 1,
                "total_registros_tdi": 1,
            }
        },
    ]

def montar_grupo_extremo(
    campo: str,
    filtros: list[dict],
    valor: float,
    limite: int,
) -> GrupoExtremo:
    filtro = {"$and": filtros + [{campo: valor}]}

    empatados = db["taxas_tdi"].count_documents(filtro)

    taxas = list(
        db["taxas_tdi"]
        .find(filtro)
        .sort("municipio_codigo_ibge", 1)
        .limit(limite)
    )

    municipios = {
        municipio["codigo_ibge"]: municipio
        for municipio in db["municipios"].find(
            {
                "codigo_ibge": {
                    "$in": [taxa["municipio_codigo_ibge"] for taxa in taxas]
                }
            },
            {"codigo_ibge": 1, "nome": 1, "uf_sigla": 1},
        )
    }

    amostra = []

    for taxa in taxas:
        municipio = municipios.get(taxa["municipio_codigo_ibge"], {})

        amostra.append(
            MunicipioValor(
                codigo_ibge=taxa["municipio_codigo_ibge"],
                nome=municipio.get("nome"),
                uf_sigla=municipio.get("uf_sigla"),
                valor=valor,
            )
        )

    return GrupoExtremo(
        valor=valor,
        quantidade_municipios=empatados,
        amostra=amostra,
    )

@router.get("/contagens", response_model=RespostaContagens)
def contagens():
    colecoes = {nome: db[nome].count_documents({}) for nome in COLECOES}

    anos = sorted(db["taxas_tdi"].distinct("ano_referencia"))
    taxas_por_ano = {
        str(ano): db["taxas_tdi"].count_documents({"ano_referencia": ano})
        for ano in anos
    }

    soma = list(
        db["municipios"].aggregate(
            [
                {
                    "$group": {
                        "_id": None,
                        "soma": {"$sum": "$quantidade_registros_tdi"},
                    }
                }
            ]
        )
    )
    soma_registros = soma[0]["soma"] if soma else 0

    return RespostaContagens(
        colecoes=colecoes,
        taxas_por_ano=taxas_por_ano,
        consistencia_contadores=ConsistenciaContadores(
            registros_em_taxas_tdi=colecoes["taxas_tdi"],
            soma_registros_nos_municipios=soma_registros,
            consistente=soma_registros == colecoes["taxas_tdi"],
        ),
    )

@router.get("/municipios-por-uf", response_model=RespostaMunicipiosPorUF)
def municipios_por_uf():
    linhas = list(db["municipios"].aggregate(pipeline_municipios_por_uf()))

    nomes = {
        uf["sigla"]: uf.get("nome")
        for uf in db["ufs"].find(
            {"sigla": {"$in": [linha["uf_sigla"] for linha in linhas]}},
            {"sigla": 1, "nome": 1},
        )
    }

    return RespostaMunicipiosPorUF(
        total_municipios=db["municipios"].count_documents({}),
        resultados=[
            ItemMunicipiosPorUF(
                uf_sigla=linha["uf_sigla"],
                nome=nomes.get(linha["uf_sigla"]),
                quantidade_municipios=linha["quantidade_municipios"],
                total_registros_tdi=linha["total_registros_tdi"],
            )
            for linha in linhas
        ],
    )

@router.get("/indicador", response_model=ResumoIndicador)
def resumo_indicador(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
    ufs: list[str] | None = Query(
        default=None,
        description="Restringe a uma ou mais UFs. Ex.: ufs=CE&ufs=PE",
    ),
    limite: int = Query(
        default=5,
        ge=1,
        le=50,
        description="Tamanho da amostra de municípios com maior e menor valor",
    ),
):
    campo = CAMPOS_INDICADOR[indicador]
    ano = resolver_ano(ano_referencia)

    filtros = montar_filtros_base(
        campo,
        ano,
        localizacao,
        dependencia_administrativa,
        codigos_das_ufs(ufs),
    )

    resumo = list(db["taxas_tdi"].aggregate(pipeline_resumo(campo, filtros)))

    if not resumo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhum dado encontrado para esse recorte.",
        )

    resumo = resumo[0]

    return ResumoIndicador(
        indicador=indicador,
        ano_referencia=ano,
        localizacao=localizacao,
        dependencia_administrativa=dependencia_administrativa,
        quantidade_municipios=resumo["quantidade_municipios"],
        media=resumo["media"],
        minimo=resumo["minimo"],
        maximo=resumo["maximo"],
        com_maior_valor=montar_grupo_extremo(
            campo, filtros, resumo["maximo"], limite
        ),
        com_menor_valor=montar_grupo_extremo(
            campo, filtros, resumo["minimo"], limite
        ),
    )
