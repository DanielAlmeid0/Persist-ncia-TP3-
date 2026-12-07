from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pymongo.errors import DuplicateKeyError

from app.database import db
from app.models.schemas import (
    RegiaoCreate,
    RegiaoResponse,
    UFCreate,
    UFResponse,
    MunicipioCreate,
    MunicipioResponse,
    validar_object_id,
    serializar_documento,
)


router = APIRouter(tags=["Coleções principais"])


# ============================================================
# MODELOS PARA ATUALIZAÇÃO PARCIAL (PATCH)
# ============================================================

class RegiaoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: str | None = Field(default=None, min_length=2, max_length=50)

    @model_validator(mode="after")
    def validar_patch(self):
        if not self.model_fields_set or self.nome is None:
            raise ValueError("Informe um nome válido para atualização.")
        return self


class UFPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sigla: str | None = Field(default=None, min_length=2, max_length=2)
    nome: str | None = Field(default=None, min_length=2, max_length=60)
    regiao_codigo: int | None = Field(default=None, ge=1, le=5)

    @field_validator("sigla")
    @classmethod
    def padronizar_sigla(cls, valor):
        if valor is None:
            return valor
        return valor.upper()

    @model_validator(mode="after")
    def validar_patch(self):
        if not self.model_fields_set:
            raise ValueError("Informe pelo menos um campo.")

        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Os campos informados não podem ser nulos.")

        return self


class MunicipioPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: str = Field(min_length=2, max_length=100)


# ============================================================
# FUNÇÕES AUXILIARES
# ============================================================

def agora():
    return datetime.now(timezone.utc)


def obter_documento(colecao, id: str):
    object_id = validar_object_id(id)

    documento = colecao.find_one({"_id": object_id})

    if documento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Documento não encontrado.",
        )

    return documento


def converter_resposta(modelo, documento):
    return modelo.model_validate(serializar_documento(documento))


def validar_regiao(codigo: int):
    regiao = db["regioes"].find_one({"codigo": codigo})

    if regiao is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Região informada não existe.",
        )

    return regiao


def validar_uf(codigo_ibge: str):
    uf = db["ufs"].find_one({"codigo_ibge": codigo_ibge})

    if uf is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="UF informada não existe.",
        )

    return uf


def validar_relacao_uf_regiao(codigo_ibge: str, regiao_codigo: int):
    if int(codigo_ibge[0]) != regiao_codigo:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="O código da região não corresponde ao código IBGE da UF.",
        )

    validar_regiao(regiao_codigo)


def validar_relacao_municipio_uf(payload: MunicipioCreate):
    uf = validar_uf(payload.uf_codigo_ibge)
    regiao = validar_regiao(uf["regiao_codigo"])

    codigo_municipio = str(payload.codigo_ibge).zfill(7)

    if codigo_municipio[:2] != payload.uf_codigo_ibge:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="O código IBGE do município não corresponde à UF informada.",
        )

    if payload.uf_sigla != uf["sigla"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A sigla informada não corresponde à UF.",
        )

    if payload.regiao_nome != regiao["nome"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A região informada não corresponde à UF.",
        )

    return uf, regiao


def recalcular_contadores_uf(codigo_ibge: str):
    ufs = db["ufs"]
    municipios = db["municipios"]
    taxas = db["taxas_tdi"]

    codigos_municipios = list(
        municipios.distinct(
            "codigo_ibge",
            {"uf_codigo_ibge": codigo_ibge},
        )
    )

    quantidade_registros = 0
    anos = []

    if codigos_municipios:
        filtro = {
            "municipio_codigo_ibge": {
                "$in": codigos_municipios
            }
        }

        quantidade_registros = taxas.count_documents(filtro)
        anos = sorted(taxas.distinct("ano_referencia", filtro))

    uf = ufs.find_one({"codigo_ibge": codigo_ibge})

    if uf is None:
        return

    ufs.update_one(
        {"codigo_ibge": codigo_ibge},
        {
            "$set": {
                "quantidade_municipios": len(codigos_municipios),
                "quantidade_registros_tdi": quantidade_registros,
                "anos_disponiveis": anos,
                "atualizado_em": agora(),
            }
        },
    )


def recalcular_contadores_regiao(regiao_codigo: int):
    regioes = db["regioes"]
    ufs = db["ufs"]
    municipios = db["municipios"]
    taxas = db["taxas_tdi"]

    codigos_ufs = list(
        ufs.distinct(
            "codigo_ibge",
            {"regiao_codigo": regiao_codigo},
        )
    )

    codigos_municipios = []

    if codigos_ufs:
        codigos_municipios = list(
            municipios.distinct(
                "codigo_ibge",
                {"uf_codigo_ibge": {"$in": codigos_ufs}},
            )
        )

    quantidade_registros = 0
    anos = []

    if codigos_municipios:
        filtro = {
            "municipio_codigo_ibge": {
                "$in": codigos_municipios
            }
        }

        quantidade_registros = taxas.count_documents(filtro)
        anos = sorted(taxas.distinct("ano_referencia", filtro))

    regioes.update_one(
        {"codigo": regiao_codigo},
        {
            "$set": {
                "quantidade_ufs": len(codigos_ufs),
                "quantidade_municipios": len(codigos_municipios),
                "quantidade_registros_tdi": quantidade_registros,
                "anos_disponiveis": anos,
                "atualizado_em": agora(),
            }
        },
    )

@router.post(
    "/regioes",
    response_model=RegiaoResponse,
    status_code=status.HTTP_201_CREATED,
)
def criar_regiao(payload: RegiaoCreate):
    documento = payload.model_dump()

    documento.update({
        "quantidade_ufs": 0,
        "quantidade_municipios": 0,
        "quantidade_registros_tdi": 0,
        "anos_disponiveis": [],
        "criado_em": agora(),
        "atualizado_em": agora(),
    })

    try:
        resultado = db["regioes"].insert_one(documento)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=409,
            detail="Já existe uma região com esse código.",
        )

    criado = db["regioes"].find_one({"_id": resultado.inserted_id})
    return converter_resposta(RegiaoResponse, criado)


@router.get("/regioes", response_model=list[RegiaoResponse])
def listar_regioes(
    limite: int = Query(default=100, ge=1, le=1000),
):
    documentos = db["regioes"].find().limit(limite)

    return [
        converter_resposta(RegiaoResponse, documento)
        for documento in documentos
    ]


@router.get("/regioes/{id}", response_model=RegiaoResponse)
def buscar_regiao(id: str):
    documento = obter_documento(db["regioes"], id)
    return converter_resposta(RegiaoResponse, documento)


@router.put("/regioes/{id}", response_model=RegiaoResponse)
def substituir_regiao(id: str, payload: RegiaoCreate):
    documento = obter_documento(db["regioes"], id)

    if payload.codigo != documento["codigo"]:
        raise HTTPException(
            status_code=409,
            detail="O código da região é imutável.",
        )

    novo_nome = payload.nome

    db["regioes"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "nome": novo_nome,
                "atualizado_em": agora(),
            }
        },
    )

    codigos_ufs = list(
        db["ufs"].distinct(
            "codigo_ibge",
            {"regiao_codigo": documento["codigo"]},
        )
    )

    if codigos_ufs:
        db["municipios"].update_many(
            {"uf_codigo_ibge": {"$in": codigos_ufs}},
            {
                "$set": {
                    "regiao_nome": novo_nome,
                    "atualizado_em": agora(),
                }
            },
        )

    atualizado = db["regioes"].find_one({"_id": documento["_id"]})
    return converter_resposta(RegiaoResponse, atualizado)


@router.patch("/regioes/{id}", response_model=RegiaoResponse)
def atualizar_regiao(id: str, payload: RegiaoPatch):
    documento = obter_documento(db["regioes"], id)

    db["regioes"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "nome": payload.nome,
                "atualizado_em": agora(),
            }
        },
    )

    codigos_ufs = list(
        db["ufs"].distinct(
            "codigo_ibge",
            {"regiao_codigo": documento["codigo"]},
        )
    )

    if codigos_ufs:
        db["municipios"].update_many(
            {"uf_codigo_ibge": {"$in": codigos_ufs}},
            {
                "$set": {
                    "regiao_nome": payload.nome,
                    "atualizado_em": agora(),
                }
            },
        )

    atualizado = db["regioes"].find_one({"_id": documento["_id"]})
    return converter_resposta(RegiaoResponse, atualizado)


@router.delete("/regioes/{id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_regiao(id: str):
    documento = obter_documento(db["regioes"], id)

    possui_ufs = db["ufs"].count_documents({
        "regiao_codigo": documento["codigo"]
    })

    if possui_ufs:
        raise HTTPException(
            status_code=409,
            detail="Não é possível excluir uma região que possui UFs vinculadas.",
        )

    db["regioes"].delete_one({"_id": documento["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/ufs",
    response_model=UFResponse,
    status_code=status.HTTP_201_CREATED,
)
def criar_uf(payload: UFCreate):
    validar_relacao_uf_regiao(
        payload.codigo_ibge,
        payload.regiao_codigo,
    )

    documento = payload.model_dump()

    documento.update({
        "quantidade_municipios": 0,
        "quantidade_registros_tdi": 0,
        "anos_disponiveis": [],
        "criado_em": agora(),
        "atualizado_em": agora(),
    })

    try:
        resultado = db["ufs"].insert_one(documento)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=409,
            detail="Já existe uma UF com esse código IBGE.",
        )

    recalcular_contadores_regiao(payload.regiao_codigo)

    criado = db["ufs"].find_one({"_id": resultado.inserted_id})
    return converter_resposta(UFResponse, criado)


@router.get("/regioes", response_model=list[RegiaoResponse])
def listar_regioes(
    ordenar_por: Literal["codigo", "nome"] = "codigo",
    ordem: Literal["asc", "desc"] = "asc",
    pular: int = Query(default=0, ge=0),
    limite: int = Query(default=100, ge=1, le=1000),
):
    direcao = 1 if ordem == "asc" else -1
    documentos = (
        db["regioes"]
        .find()
        .sort(ordenar_por, direcao)
        .skip(pular)
        .limit(limite)
    )

    return [
        converter_resposta(RegiaoResponse, documento)
        for documento in documentos
    ]


@router.get("/ufs/{id}", response_model=UFResponse)
def buscar_uf(id: str):
    documento = obter_documento(db["ufs"], id)
    return converter_resposta(UFResponse, documento)


@router.put("/ufs/{id}", response_model=UFResponse)
def substituir_uf(id: str, payload: UFCreate):
    documento = obter_documento(db["ufs"], id)

    if payload.codigo_ibge != documento["codigo_ibge"]:
        raise HTTPException(
            status_code=409,
            detail="O código IBGE da UF é imutável.",
        )

    validar_relacao_uf_regiao(
        payload.codigo_ibge,
        payload.regiao_codigo,
    )

    regiao_anterior = documento["regiao_codigo"]

    db["ufs"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "sigla": payload.sigla,
                "nome": payload.nome,
                "regiao_codigo": payload.regiao_codigo,
                "atualizado_em": agora(),
            }
        },
    )

    db["municipios"].update_many(
        {"uf_codigo_ibge": payload.codigo_ibge},
        {
            "$set": {
                "uf_sigla": payload.sigla,
                "regiao_nome": db["regioes"].find_one(
                    {"codigo": payload.regiao_codigo}
                )["nome"],
                "atualizado_em": agora(),
            }
        },
    )

    recalcular_contadores_uf(payload.codigo_ibge)
    recalcular_contadores_regiao(regiao_anterior)

    if regiao_anterior != payload.regiao_codigo:
        recalcular_contadores_regiao(payload.regiao_codigo)

    atualizado = db["ufs"].find_one({"_id": documento["_id"]})
    return converter_resposta(UFResponse, atualizado)


@router.patch("/ufs/{id}", response_model=UFResponse)
def atualizar_uf(id: str, payload: UFPatch):
    documento = obter_documento(db["ufs"], id)
    dados = payload.model_dump(exclude_unset=True)

    codigo = documento["codigo_ibge"]
    regiao_anterior = documento["regiao_codigo"]

    nova_sigla = dados.get("sigla", documento["sigla"])
    novo_nome = dados.get("nome", documento["nome"])
    nova_regiao = dados.get("regiao_codigo", regiao_anterior)

    validar_relacao_uf_regiao(codigo, nova_regiao)

    regiao = validar_regiao(nova_regiao)

    db["ufs"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "sigla": nova_sigla,
                "nome": novo_nome,
                "regiao_codigo": nova_regiao,
                "atualizado_em": agora(),
            }
        },
    )

    db["municipios"].update_many(
        {"uf_codigo_ibge": codigo},
        {
            "$set": {
                "uf_sigla": nova_sigla,
                "regiao_nome": regiao["nome"],
                "atualizado_em": agora(),
            }
        },
    )

    recalcular_contadores_uf(codigo)
    recalcular_contadores_regiao(regiao_anterior)

    if regiao_anterior != nova_regiao:
        recalcular_contadores_regiao(nova_regiao)

    atualizado = db["ufs"].find_one({"_id": documento["_id"]})
    return converter_resposta(UFResponse, atualizado)


@router.delete("/ufs/{id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_uf(id: str):
    documento = obter_documento(db["ufs"], id)

    possui_municipios = db["municipios"].count_documents({
        "uf_codigo_ibge": documento["codigo_ibge"]
    })

    if possui_municipios:
        raise HTTPException(
            status_code=409,
            detail="Não é possível excluir uma UF que possui municípios vinculados.",
        )

    db["ufs"].delete_one({"_id": documento["_id"]})
    recalcular_contadores_regiao(documento["regiao_codigo"])

    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.post(
    "/municipios",
    response_model=MunicipioResponse,
    status_code=status.HTTP_201_CREATED,
)
def criar_municipio(payload: MunicipioCreate):
    uf, regiao = validar_relacao_municipio_uf(payload)

    documento = payload.model_dump()

    documento.update({
        "quantidade_registros_tdi": 0,
        "anos_disponiveis": [],
        "criado_em": agora(),
        "atualizado_em": agora(),
    })

    try:
        resultado = db["municipios"].insert_one(documento)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=409,
            detail="Já existe um município com esse código IBGE.",
        )

    recalcular_contadores_uf(uf["codigo_ibge"])
    recalcular_contadores_regiao(regiao["codigo"])

    criado = db["municipios"].find_one({"_id": resultado.inserted_id})
    return converter_resposta(MunicipioResponse, criado)


@router.get("/municipios", response_model=list[MunicipioResponse])
def listar_municipios(
    ordenar_por: Literal[
        "codigo_ibge", "nome", "uf_sigla", "uf_codigo_ibge", "regiao_nome"
    ] = "codigo_ibge",
    ordem: Literal["asc", "desc"] = "asc",
    pular: int = Query(default=0, ge=0),
    limite: int = Query(default=100, ge=1, le=1000),
):
    direcao = 1 if ordem == "asc" else -1
    documentos = (
        db["municipios"]
        .find()
        .sort(ordenar_por, direcao)
        .skip(pular)
        .limit(limite)
    )

    return [
        converter_resposta(MunicipioResponse, documento)
        for documento in documentos
    ]


@router.get("/municipios/{id}", response_model=MunicipioResponse)
def buscar_municipio(id: str):
    documento = obter_documento(db["municipios"], id)
    return converter_resposta(MunicipioResponse, documento)


@router.put("/municipios/{id}", response_model=MunicipioResponse)
def substituir_municipio(id: str, payload: MunicipioCreate):
    documento = obter_documento(db["municipios"], id)

    if payload.codigo_ibge != documento["codigo_ibge"]:
        raise HTTPException(
            status_code=409,
            detail="O código IBGE do município é imutável.",
        )

    validar_relacao_municipio_uf(payload)

    db["municipios"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "nome": payload.nome,
                "uf_codigo_ibge": payload.uf_codigo_ibge,
                "uf_sigla": payload.uf_sigla,
                "regiao_nome": payload.regiao_nome,
                "atualizado_em": agora(),
            }
        },
    )

    atualizado = db["municipios"].find_one({"_id": documento["_id"]})
    return converter_resposta(MunicipioResponse, atualizado)


@router.patch("/municipios/{id}", response_model=MunicipioResponse)
def atualizar_municipio(id: str, payload: MunicipioPatch):
    documento = obter_documento(db["municipios"], id)

    db["municipios"].update_one(
        {"_id": documento["_id"]},
        {
            "$set": {
                "nome": payload.nome,
                "atualizado_em": agora(),
            }
        },
    )

    atualizado = db["municipios"].find_one({"_id": documento["_id"]})
    return converter_resposta(MunicipioResponse, atualizado)


@router.delete("/municipios/{id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_municipio(id: str):
    documento = obter_documento(db["municipios"], id)
    codigo = documento["codigo_ibge"]

    possui_taxas = db["taxas_tdi"].count_documents({
        "municipio_codigo_ibge": codigo
    })

    if possui_taxas:
        raise HTTPException(
            status_code=409,
            detail="Não é possível excluir um município que possui taxas TDI.",
        )

    possui_comparativos = db["comparativos"].count_documents({
        "municipios_codigos": codigo
    })

    if possui_comparativos:
        raise HTTPException(
            status_code=409,
            detail="Não é possível excluir um município usado em comparativos.",
        )

    db["municipios"].delete_one({"_id": documento["_id"]})

    recalcular_contadores_uf(documento["uf_codigo_ibge"])
    recalcular_contadores_regiao(
        int(documento["uf_codigo_ibge"][0])
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)