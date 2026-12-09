"""
Consultas que juntam coleções com $lookup.

POR QUE REFERÊNCIA (e não embedding) NESTE PROJETO
- taxas_tdi tem 65.608 documentos (até 18 por município). Embutir isso em
  municipios deixaria cada município enorme e duplicaria dados que também
  são consultados e agregados sozinhos (média por UF, ranking...).
- A relação município x comparativo é N:N: um comparativo guarda só a lista
  de códigos IBGE, e o mesmo município pode estar em vários comparativos.
  Embutir o município em cada comparativo o repetiria e o deixaria
  desatualizado.
- Todas as referências usam o CÓDIGO da entidade (não o ObjectId), então
  reimportar os dados não quebra os vínculos.
- O $lookup junta só quando a consulta precisa do conjunto.
Nome de município não é único; a junção é sempre pelo código IBGE.
"""

from fastapi import APIRouter, HTTPException, Path, Query, status
from pydantic import BaseModel

from app.database import db
from app.models.schemas import (
    DependenciaAdministrativa,
    EnsinoFundamental,
    EnsinoMedio,
    Localizacao,
)
from app.routers.consultas import CAMPOS_INDICADOR
from app.routers.principais import obter_documento


router = APIRouter(prefix="/relacionamentos", tags=["relacionamentos"])



class UFResumo(BaseModel):
    codigo_ibge: str
    sigla: str | None = None
    nome: str | None = None


class RegiaoResumo(BaseModel):
    codigo: int
    nome: str | None = None


class TaxaDoMunicipio(BaseModel):
    ano_referencia: int
    localizacao: str
    dependencia_administrativa: str
    ensino_fundamental: EnsinoFundamental
    ensino_medio: EnsinoMedio


class MunicipioDetalhado(BaseModel):
    codigo_ibge: int
    nome: str
    uf: UFResumo | None = None
    regiao: RegiaoResumo | None = None
    quantidade_registros_tdi: int | None = None
    anos_disponiveis: list[int] = []
    taxas: list[TaxaDoMunicipio]


class ValorAno(BaseModel):
    ano_referencia: int
    valor: float


class MunicipioNoComparativo(BaseModel):
    codigo_ibge: int
    nome: str
    uf_sigla: str | None = None
    valores: list[ValorAno]


class ComparativoDetalhado(BaseModel):
    id: str
    nome: str
    descricao: str | None = None
    indicador: str
    localizacao: str
    dependencia_administrativa: str
    ano_inicio: int
    ano_fim: int
    municipios: list[MunicipioNoComparativo]
    municipios_nao_encontrados: list[int]



def pipeline_municipio_detalhado(codigo_ibge: int, filtros_taxa: dict) -> list[dict]:
    """
    municipios -> ufs -> regioes, e municipios -> taxas_tdi.
    O $lookup das taxas usa let + pipeline para filtrar DENTRO da junção.
    """
    return [
        {"$match": {"codigo_ibge": codigo_ibge}},
        {
            "$lookup": {
                "from": "ufs",
                "localField": "uf_codigo_ibge",
                "foreignField": "codigo_ibge",
                "as": "uf",
            }
        },
        {"$unwind": {"path": "$uf", "preserveNullAndEmptyArrays": True}},
        {
            "$lookup": {
                "from": "regioes",
                "localField": "uf.regiao_codigo",
                "foreignField": "codigo",
                "as": "regiao",
            }
        },
        {"$unwind": {"path": "$regiao", "preserveNullAndEmptyArrays": True}},
        {
            "$lookup": {
                "from": "taxas_tdi",
                "let": {"codigo": "$codigo_ibge"},
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$eq": ["$municipio_codigo_ibge", "$$codigo"]
                            },
                            **filtros_taxa,
                        }
                    },
                    {
                        "$sort": {
                            "ano_referencia": 1,
                            "localizacao": 1,
                            "dependencia_administrativa": 1,
                        }
                    },
                    {
                        "$project": {
                            "_id": 0,
                            "ano_referencia": 1,
                            "localizacao": 1,
                            "dependencia_administrativa": 1,
                            "ensino_fundamental": 1,
                            "ensino_medio": 1,
                        }
                    },
                ],
                "as": "taxas",
            }
        },
    ]


def pipeline_comparativo_detalhado(object_id, campo: str) -> list[dict]:
    """
    comparativos -> municipios (N:N: o localField é uma LISTA de códigos)
    e comparativos -> taxas_tdi (recorte definido pelo próprio comparativo).
    """
    return [
        {"$match": {"_id": object_id}},
        {
            "$lookup": {
                "from": "municipios",
                "localField": "municipios_codigos",
                "foreignField": "codigo_ibge",
                "as": "municipios",
            }
        },
        {
            "$lookup": {
                "from": "taxas_tdi",
                "let": {
                    "codigos": "$municipios_codigos",
                    "localizacao": "$localizacao",
                    "dependencia": "$dependencia_administrativa",
                    "inicio": "$ano_inicio",
                    "fim": "$ano_fim",
                },
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$and": [
                                    {"$in": ["$municipio_codigo_ibge", "$$codigos"]},
                                    {"$eq": ["$localizacao", "$$localizacao"]},
                                    {
                                        "$eq": [
                                            "$dependencia_administrativa",
                                            "$$dependencia",
                                        ]
                                    },
                                    {"$gte": ["$ano_referencia", "$$inicio"]},
                                    {"$lte": ["$ano_referencia", "$$fim"]},
                                ]
                            },
                            campo: {"$exists": True},
                        }
                    },
                    {"$sort": {"municipio_codigo_ibge": 1, "ano_referencia": 1}},
                    {
                        "$project": {
                            "_id": 0,
                            "municipio_codigo_ibge": 1,
                            "ano_referencia": 1,
                            "valor": f"${campo}",
                        }
                    },
                ],
                "as": "taxas",
            }
        },
    ]


def obter_valor(documento: dict, campo: str):
    valor = documento

    for parte in campo.split("."):
        valor = valor[parte]

    return valor



def montar_municipio_detalhado(documento: dict) -> MunicipioDetalhado:
    uf = documento.get("uf")
    regiao = documento.get("regiao")

    return MunicipioDetalhado(
        codigo_ibge=documento["codigo_ibge"],
        nome=documento["nome"],
        uf=(
            UFResumo(
                codigo_ibge=uf["codigo_ibge"],
                sigla=uf.get("sigla"),
                nome=uf.get("nome"),
            )
            if uf
            else None
        ),
        regiao=(
            RegiaoResumo(codigo=regiao["codigo"], nome=regiao.get("nome"))
            if regiao
            else None
        ),
        quantidade_registros_tdi=documento.get("quantidade_registros_tdi"),
        anos_disponiveis=documento.get("anos_disponiveis", []),
        taxas=[TaxaDoMunicipio(**taxa) for taxa in documento["taxas"]],
    )


def montar_comparativo_detalhado(documento: dict) -> ComparativoDetalhado:
    valores_por_municipio = {}

    for taxa in documento["taxas"]:
        valores_por_municipio.setdefault(
            taxa["municipio_codigo_ibge"], []
        ).append(
            ValorAno(
                ano_referencia=taxa["ano_referencia"],
                valor=taxa["valor"],
            )
        )

    municipios = sorted(
        documento["municipios"],
        key=lambda municipio: (municipio["nome"], municipio["codigo_ibge"]),
    )

    encontrados = {municipio["codigo_ibge"] for municipio in municipios}
    nao_encontrados = sorted(set(documento["municipios_codigos"]) - encontrados)

    return ComparativoDetalhado(
        id=str(documento["_id"]),
        nome=documento["nome"],
        descricao=documento.get("descricao"),
        indicador=documento["indicador"],
        localizacao=documento["localizacao"],
        dependencia_administrativa=documento["dependencia_administrativa"],
        ano_inicio=documento["ano_inicio"],
        ano_fim=documento["ano_fim"],
        municipios=[
            MunicipioNoComparativo(
                codigo_ibge=municipio["codigo_ibge"],
                nome=municipio["nome"],
                uf_sigla=municipio.get("uf_sigla"),
                valores=valores_por_municipio.get(municipio["codigo_ibge"], []),
            )
            for municipio in municipios
        ],
        municipios_nao_encontrados=nao_encontrados,
    )



@router.get(
    "/municipios/{codigo_ibge}",
    response_model=MunicipioDetalhado,
    response_model_exclude_none=True,
)
def municipio_com_relacionamentos(
    codigo_ibge: int = Path(ge=1000000, le=9999999),
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao | None = None,
    dependencia_administrativa: DependenciaAdministrativa | None = None,
):
    """
    Um município com a sua UF, a sua região e as suas taxas, juntando
    municipios, ufs, regioes e taxas_tdi com $lookup.
    Sem filtros, devolve todas as taxas do município (até 18 linhas).
    """
    filtros_taxa = {}

    if ano_referencia is not None:
        filtros_taxa["ano_referencia"] = ano_referencia

    if localizacao is not None:
        filtros_taxa["localizacao"] = localizacao

    if dependencia_administrativa is not None:
        filtros_taxa["dependencia_administrativa"] = dependencia_administrativa

    resultado = list(
        db["municipios"].aggregate(
            pipeline_municipio_detalhado(codigo_ibge, filtros_taxa)
        )
    )

    if not resultado:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Município não encontrado.",
        )

    return montar_municipio_detalhado(resultado[0])


@router.get(
    "/comparativos/{id}",
    response_model=ComparativoDetalhado,
)
def comparativo_com_municipios(id: str):
    """
    Um comparativo com os dados dos municípios e os valores do indicador
    no recorte do próprio comparativo (N:N via lista de códigos).
    municipios_nao_encontrados mostra códigos que ficaram sem município
    (referência quebrada), caso existam.
    """
    comparativo = obter_documento(db["comparativos"], id)
    campo = CAMPOS_INDICADOR[comparativo["indicador"]]

    resultado = list(
        db["comparativos"].aggregate(
            pipeline_comparativo_detalhado(comparativo["_id"], campo)
        )
    )

    return montar_comparativo_detalhado(resultado[0])
