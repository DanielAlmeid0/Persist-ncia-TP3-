from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import Field, ValidationError, model_validator
from pymongo.errors import BulkWriteError, DuplicateKeyError

from app.database import db
from app.models.schemas import (
    ComparativoCreate,
    ComparativoResponse,
    DependenciaAdministrativa,
    EnsinoFundamental,
    EnsinoMedio,
    FonteTDI,
    IndicadorComparativo,
    Localizacao,
    ModeloBase,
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
router_comparativos = APIRouter(prefix="/comparativos", tags=["comparativos"])


class TaxasLote(ModeloBase):
    taxas: list[TaxaTDICreate] = Field(min_length=1, max_length=1000)


class TaxaTDIPatch(ModeloBase):
    ensino_fundamental: EnsinoFundamental | None = None
    ensino_medio: EnsinoMedio | None = None
    fonte: FonteTDI | None = None

    @model_validator(mode="after")
    def validar_patch(self):
        if not self.model_fields_set:
            raise ValueError("Informe pelo menos um campo para atualizar.")

        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Os campos informados não podem ser nulos.")

        return self


class ComparativoPatch(ModeloBase):
    nome: str | None = Field(default=None, min_length=2, max_length=120)
    descricao: str | None = Field(default=None, min_length=2, max_length=2000)
    municipios_codigos: list[int] | None = Field(default=None, min_length=1)
    ano_inicio: int | None = Field(default=None, ge=1900, le=2100)
    ano_fim: int | None = Field(default=None, ge=1900, le=2100)
    localizacao: Localizacao | None = None
    dependencia_administrativa: DependenciaAdministrativa | None = None
    indicador: IndicadorComparativo | None = None

    @model_validator(mode="after")
    def validar_patch(self):
        if not self.model_fields_set:
            raise ValueError("Informe pelo menos um campo para atualizar.")

        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Os campos informados não podem ser nulos.")

        return self


CAMPOS_EDITAVEIS_COMPARATIVO = (
    "nome",
    "descricao",
    "municipios_codigos",
    "ano_inicio",
    "ano_fim",
    "localizacao",
    "dependencia_administrativa",
    "indicador",
)


def validar_comparativo_completo(dados: dict) -> ComparativoCreate:
    return ComparativoCreate.model_validate(dados)


def chave_taxa(taxa: TaxaTDICreate) -> tuple:
    return (
        taxa.municipio_codigo_ibge,
        taxa.ano_referencia,
        taxa.localizacao,
        taxa.dependencia_administrativa,
    )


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


def validar_municipios_existem(codigos: list[int]):
    """Rejeita a requisição se algum código IBGE não existir em municipios."""
    existentes = set(
        db["municipios"].distinct(
            "codigo_ibge",
            {"codigo_ibge": {"$in": list(codigos)}},
        )
    )

    inexistentes = sorted(set(codigos) - existentes)

    if inexistentes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Municípios inexistentes: {inexistentes}",
        )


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


@router_taxas.post("/lote", status_code=status.HTTP_201_CREATED)
def criar_taxas_em_lote(payload: TaxasLote):
    chaves = [chave_taxa(taxa) for taxa in payload.taxas]

    if len(chaves) != len(set(chaves)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="O lote contém taxas repetidas.",
        )

    codigos = {taxa.municipio_codigo_ibge for taxa in payload.taxas}
    validar_municipios_existem(sorted(codigos))

    documentos = [montar_documento_taxa(taxa) for taxa in payload.taxas]

    try:
        resultado = db["taxas_tdi"].insert_many(documentos, ordered=False)
    except BulkWriteError as erro:
        inseridas = erro.details.get("nInserted", 0)
        atualizar_contadores(codigos)

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{inseridas} de {len(documentos)} taxas foram inseridas. "
                "As demais já existiam (mesmo município, ano, "
                "localização e dependência)."
            ),
        )

    atualizar_contadores(codigos)

    return {"inseridas": len(resultado.inserted_ids)}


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
    ordenar_por: Literal[
        "ano_referencia",
        "municipio_codigo_ibge",
        "localizacao",
        "dependencia_administrativa",
    ] = "ano_referencia",
    ordem: Literal["asc", "desc"] = "asc",
    pular: int = Query(default=0, ge=0),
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

    direcao = 1 if ordem == "asc" else -1
    documentos = (
        db["taxas_tdi"]
        .find(filtro)
        .sort(ordenar_por, direcao)
        .skip(pular)
        .limit(limite)
    )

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


@router_taxas.put(
    "/{id}",
    response_model=TaxaTDIResponse,
    response_model_exclude_none=True,
)
def substituir_taxa(id: str, payload: TaxaTDICreate):
    documento = obter_documento(db["taxas_tdi"], id)

    chave_atual = (
        documento["municipio_codigo_ibge"],
        documento["ano_referencia"],
        documento["localizacao"],
        documento["dependencia_administrativa"],
    )

    if chave_taxa(payload) != chave_atual:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Município, ano, localização e dependência "
                "administrativa são imutáveis."
            ),
        )

    novo = payload.model_dump(exclude_none=True)

    db["taxas_tdi"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "ensino_fundamental": novo["ensino_fundamental"],
                "ensino_medio": novo["ensino_medio"],
                "fonte": novo["fonte"],
                "atualizado_em": agora(),
            }
        },
    )

    atualizado = db["taxas_tdi"].find_one({"_id": documento["_id"]})
    return converter_resposta(TaxaTDIResponse, atualizado)


@router_taxas.patch(
    "/{id}",
    response_model=TaxaTDIResponse,
    response_model_exclude_none=True,
)
def atualizar_taxa(id: str, payload: TaxaTDIPatch):
    documento = obter_documento(db["taxas_tdi"], id)

    alteracoes = {}

    if payload.ensino_fundamental is not None:
        for campo, valor in payload.ensino_fundamental.model_dump(
            exclude_none=True
        ).items():
            alteracoes[f"ensino_fundamental.{campo}"] = valor

    if payload.ensino_medio is not None:
        for campo, valor in payload.ensino_medio.model_dump(
            exclude_none=True
        ).items():
            alteracoes[f"ensino_medio.{campo}"] = valor

    if payload.fonte is not None:
        alteracoes["fonte"] = payload.fonte.model_dump()

    if not alteracoes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Nenhum valor informado para atualizar.",
        )

    alteracoes["atualizado_em"] = agora()

    db["taxas_tdi"].update_one(
        {"_id": documento["_id"]},
        {"$set": alteracoes},
    )

    atualizado = db["taxas_tdi"].find_one({"_id": documento["_id"]})
    return converter_resposta(TaxaTDIResponse, atualizado)


@router_taxas.delete("/lote")
def excluir_taxas_em_lote(
    municipio_codigo_ibge: int = Query(ge=1000000, le=9999999),
    ano_referencia: int = Query(ge=1900, le=2100),
):
    resultado = db["taxas_tdi"].delete_many(
        {
            "municipio_codigo_ibge": municipio_codigo_ibge,
            "ano_referencia": ano_referencia,
        }
    )

    if resultado.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhuma taxa encontrada para esse município e ano.",
        )

    atualizar_contadores({municipio_codigo_ibge})

    return {"removidas": resultado.deleted_count}


@router_taxas.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_taxa(id: str):
    documento = obter_documento(db["taxas_tdi"], id)

    db["taxas_tdi"].delete_one({"_id": documento["_id"]})

    atualizar_contadores({documento["municipio_codigo_ibge"]})

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router_comparativos.post(
    "",
    response_model=ComparativoResponse,
    status_code=status.HTTP_201_CREATED,
)
def criar_comparativo(payload: ComparativoCreate):
    validar_municipios_existem(payload.municipios_codigos)

    documento = payload.model_dump()

    momento = agora()
    documento["criado_em"] = momento
    documento["atualizado_em"] = momento

    resultado = db["comparativos"].insert_one(documento)

    criado = db["comparativos"].find_one({"_id": resultado.inserted_id})
    return converter_resposta(ComparativoResponse, criado)


@router_comparativos.get("", response_model=list[ComparativoResponse])
def listar_comparativos(
    ordenar_por: Literal[
        "nome", "ano_inicio", "ano_fim", "criado_em", "atualizado_em"
    ] = "criado_em",
    ordem: Literal["asc", "desc"] = "desc",
    pular: int = Query(default=0, ge=0),
    limite: int = Query(default=100, ge=1, le=1000),
):
    direcao = 1 if ordem == "asc" else -1
    documentos = (
        db["comparativos"]
        .find()
        .sort(ordenar_por, direcao)
        .skip(pular)
        .limit(limite)
    )

    return [
        converter_resposta(ComparativoResponse, documento)
        for documento in documentos
    ]


@router_comparativos.get("/{id}", response_model=ComparativoResponse)
def buscar_comparativo(id: str):
    documento = obter_documento(db["comparativos"], id)
    return converter_resposta(ComparativoResponse, documento)


@router_comparativos.put("/{id}", response_model=ComparativoResponse)
def substituir_comparativo(id: str, payload: ComparativoCreate):
    documento = obter_documento(db["comparativos"], id)

    validar_municipios_existem(payload.municipios_codigos)

    novos = {
        campo: getattr(payload, campo)
        for campo in CAMPOS_EDITAVEIS_COMPARATIVO
    }
    novos["atualizado_em"] = agora()

    db["comparativos"].update_one(
        {"_id": documento["_id"]},
        {"$set": novos},
    )

    atualizado = db["comparativos"].find_one({"_id": documento["_id"]})
    return converter_resposta(ComparativoResponse, atualizado)


@router_comparativos.patch("/{id}", response_model=ComparativoResponse)
def atualizar_comparativo(id: str, payload: ComparativoPatch):
    documento = obter_documento(db["comparativos"], id)

    combinado = {
        campo: documento[campo]
        for campo in CAMPOS_EDITAVEIS_COMPARATIVO
    }
    combinado.update(payload.model_dump(exclude_unset=True))

    try:
        validado = validar_comparativo_completo(combinado)
    except ValidationError as erro:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=erro.errors(),
        )

    validar_municipios_existem(validado.municipios_codigos)

    novos = {
        campo: getattr(validado, campo)
        for campo in CAMPOS_EDITAVEIS_COMPARATIVO
    }
    novos["atualizado_em"] = agora()

    db["comparativos"].update_one(
        {"_id": documento["_id"]},
        {"$set": novos},
    )

    atualizado = db["comparativos"].find_one({"_id": documento["_id"]})
    return converter_resposta(ComparativoResponse, atualizado)


@router_comparativos.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_comparativo(id: str):
    documento = obter_documento(db["comparativos"], id)

    db["comparativos"].delete_one({"_id": documento["_id"]})

    return Response(status_code=status.HTTP_204_NO_CONTENT)