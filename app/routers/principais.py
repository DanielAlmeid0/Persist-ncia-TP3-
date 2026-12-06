from datetime import datetime, timezone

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

