from fastapi import APIRouter, HTTPException, Query, status
from pymongo.errors import DuplicateKeyError

from app.database import db
from app.models.schemas import (
    DependenciaAdministrativa,
    Localizacao,
    TaxaTDICreate,
    TaxaTDIResponse,
)
from app.routers.principais import (
    agora,
    converter_resposta,
    obter_documento,
    recalcular_contadores_regiao,
    recalcular_contadores_uf,
)


router_taxas = APIRouter(prefix="/taxas-tdi", tags=["taxas_tdi"])


def montar_documento_taxa(taxa: TaxaTDICreate) -> dict:
   
    documento = taxa.model_dump(exclude_none=True)

    momento = agora()
    documento["importado_em"] = momento
    documento["atualizado_em"] = momento

    return documento


def validar_municipio_existe(codigo: int):
    municipio = db["municipios"].find_one({"codigo_ibge": codigo})

    if municipio is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Município informado não existe.",
        )

    return municipio


def recalcular_contadores_municipio(codigo: int):
    taxas = db["taxas_tdi"]
    filtro = {"municipio_codigo_ibge": codigo}

    db["municipios"].update_one(
        {"codigo_ibge": codigo},
        {
            "$set": {
                "quantidade_registros_tdi": taxas.count_documents(filtro),
                "anos_disponiveis": sorted(
                    taxas.distinct("ano_referencia", filtro)
                ),
                "atualizado_em": agora(),
            }
        },
    )


def atualizar_contadores(codigos_municipios):
   
    ufs_afetadas = set()
    regioes_afetadas = set()

    for codigo in codigos_municipios:
        recalcular_contadores_municipio(codigo)

        codigo_uf = str(codigo).zfill(7)[:2]
        ufs_afetadas.add(codigo_uf)
        regioes_afetadas.add(int(codigo_uf[0]))

    for codigo_uf in ufs_afetadas:
        recalcular_contadores_uf(codigo_uf)

    for codigo_regiao in regioes_afetadas:
        recalcular_contadores_regiao(codigo_regiao)


@router_taxas.post(
    "",
    response_model=TaxaTDIResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
)
def criar_taxa(payload: TaxaTDICreate):
    validar_municipio_existe(payload.municipio_codigo_ibge)

    documento = montar_documento_taxa(payload)

    try:
        resultado = db["taxas_tdi"].insert_one(documento)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Já existe uma taxa para esse município, ano, "
                "localização e dependência administrativa."
            ),
        )

    atualizar_contadores({payload.municipio_codigo_ibge})

    criado = db["taxas_tdi"].find_one({"_id": resultado.inserted_id})
    return converter_resposta(TaxaTDIResponse, criado)


@router_taxas.get(
    "",
    response_model=list[TaxaTDIResponse],
    response_model_exclude_none=True,
)
def listar_taxas(
    municipio_codigo_ibge: int | None = Query(
        default=None, ge=1000000, le=9999999
    ),
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao | None = None,
    dependencia_administrativa: DependenciaAdministrativa | None = None,
    limite: int = Query(default=100, ge=1, le=1000),
):
    filtro = {}

    if municipio_codigo_ibge is not None:
        filtro["municipio_codigo_ibge"] = municipio_codigo_ibge

    if ano_referencia is not None:
        filtro["ano_referencia"] = ano_referencia

    if localizacao is not None:
        filtro["localizacao"] = localizacao

    if dependencia_administrativa is not None:
        filtro["dependencia_administrativa"] = dependencia_administrativa

    documentos = db["taxas_tdi"].find(filtro).limit(limite)

    return [
        converter_resposta(TaxaTDIResponse, documento)
        for documento in documentos
    ]


@router_taxas.get(
    "/{id}",
    response_model=TaxaTDIResponse,
    response_model_exclude_none=True,
)
def buscar_taxa(id: str):
    documento = obter_documento(db["taxas_tdi"], id)
    return converter_resposta(TaxaTDIResponse, documento)