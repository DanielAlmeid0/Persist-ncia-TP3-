from datetime import datetime, timezone
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ModeloBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


def agora_utc():
    return datetime.now(timezone.utc)


Localizacao = Literal["Total", "Urbana", "Rural"]

DependenciaAdministrativa = Literal[
    "Total",
    "Pública",
    "Federal",
    "Estadual",
    "Municipal",
    "Privada",
]

IndicadorComparativo = Literal[
    "fundamental_total",
    "anos_iniciais",
    "anos_finais",
    "medio_total",
]

# Todas as taxas devem estar entre 0 e 100.
Percentual = Annotated[
    float,
    Field(ge=0, le=100),
]


class EnsinoFundamental(ModeloBase):
    total: Percentual | None = None
    anos_iniciais: Percentual | None = None
    anos_finais: Percentual | None = None

    ano_1: Percentual | None = None
    ano_2: Percentual | None = None
    ano_3: Percentual | None = None
    ano_4: Percentual | None = None
    ano_5: Percentual | None = None
    ano_6: Percentual | None = None
    ano_7: Percentual | None = None
    ano_8: Percentual | None = None
    ano_9: Percentual | None = None


class EnsinoMedio(ModeloBase):
    total: Percentual | None = None
    serie_1: Percentual | None = None
    serie_2: Percentual | None = None
    serie_3: Percentual | None = None
    serie_4: Percentual | None = None


class FonteTDI(ModeloBase):
    orgao: str
    arquivo: str
    url: str



class RegiaoCreate(ModeloBase):
    codigo: int = Field(ge=1, le=5)
    nome: str = Field(min_length=2, max_length=50)


class RegiaoResponse(RegiaoCreate):
    id: str = Field(alias="_id")

    quantidade_ufs: int = Field(ge=0)
    quantidade_municipios: int = Field(ge=0)
    quantidade_registros_tdi: int = Field(ge=0)

    anos_disponiveis: list[int]

    criado_em: datetime
    atualizado_em: datetime



class UFCreate(ModeloBase):
    codigo_ibge: str = Field(pattern=r"^\d{2}$")
    sigla: str = Field(min_length=2, max_length=2)
    nome: str = Field(min_length=2, max_length=60)
    regiao_codigo: int = Field(ge=1, le=5)

    @field_validator("sigla")
    @classmethod
    def padronizar_sigla(cls, valor: str) -> str:
        return valor.upper()


class UFResponse(UFCreate):
    id: str = Field(alias="_id")

    quantidade_municipios: int = Field(ge=0)
    quantidade_registros_tdi: int = Field(ge=0)

    anos_disponiveis: list[int]

    criado_em: datetime
    atualizado_em: datetime



class MunicipioCreate(ModeloBase):
    codigo_ibge: int = Field(ge=1000000, le=9999999)
    nome: str = Field(min_length=2, max_length=100)

    uf_codigo_ibge: str = Field(pattern=r"^\d{2}$")
    uf_sigla: str = Field(min_length=2, max_length=2)
    regiao_nome: str = Field(min_length=2, max_length=50)

    @field_validator("uf_sigla")
    @classmethod
    def padronizar_sigla(cls, valor: str) -> str:
        return valor.upper()


class MunicipioResponse(MunicipioCreate):
    id: str = Field(alias="_id")

    quantidade_registros_tdi: int = Field(ge=0)
    anos_disponiveis: list[int]

    criado_em: datetime
    atualizado_em: datetime



class TaxaTDICreate(ModeloBase):
    municipio_codigo_ibge: int = Field(
        ge=1000000,
        le=9999999,
    )

    ano_referencia: int = Field(ge=1900, le=2100)

    localizacao: Localizacao
    dependencia_administrativa: DependenciaAdministrativa

    ensino_fundamental: EnsinoFundamental
    ensino_medio: EnsinoMedio

    fonte: FonteTDI

    importado_em: datetime = Field(default_factory=agora_utc)
    atualizado_em: datetime = Field(default_factory=agora_utc)


class TaxaTDIResponse(TaxaTDICreate):
    id: str = Field(alias="_id")



class ComparativoCreate(ModeloBase):
    nome: str = Field(min_length=2, max_length=120)
    descricao: str = Field(min_length=2, max_length=2000)

    municipios_codigos: list[int] = Field(min_length=1)

    ano_inicio: int = Field(ge=1900, le=2100)
    ano_fim: int = Field(ge=1900, le=2100)

    localizacao: Localizacao
    dependencia_administrativa: DependenciaAdministrativa

    indicador: IndicadorComparativo

    criado_em: datetime = Field(default_factory=agora_utc)
    atualizado_em: datetime = Field(default_factory=agora_utc)

    @field_validator("municipios_codigos")
    @classmethod
    def validar_codigos_municipios(
        cls,
        codigos: list[int],
    ) -> list[int]:
        if any(codigo < 1000000 or codigo > 9999999 for codigo in codigos):
            raise ValueError("Todos os códigos IBGE devem ter 7 dígitos.")

        if len(codigos) != len(set(codigos)):
            raise ValueError("A lista de municípios não pode conter duplicatas.")

        return codigos

    @model_validator(mode="after")
    def validar_intervalo_anos(self):
        if self.ano_inicio > self.ano_fim:
            raise ValueError(
                "O ano inicial não pode ser maior que o ano final."
            )

        return self


class ComparativoResponse(ComparativoCreate):
    id: str = Field(alias="_id")



def validar_object_id(id_str: str) -> ObjectId:
    """
    Valida um ObjectId recebido pela URL.

    Retorna HTTP 400 se o identificador for inválido.
    """

    if not ObjectId.is_valid(id_str):
        raise HTTPException(
            status_code=400,
            detail="ObjectId inválido.",
        )

    return ObjectId(id_str)


def serializar_documento(documento: dict | None) -> dict | None:
    """
    Converte o campo _id (ObjectId) para string.

    Isso permite retornar documentos do MongoDB
    nas respostas JSON da API.
    """

    if documento is None:
        return None

    resultado = documento.copy()

    if "_id" in resultado:
        resultado["_id"] = str(resultado["_id"])

    return resultado


def serializar_documentos(documentos: list[dict]) -> list[dict]:
    """
    Serializa uma lista de documentos do MongoDB.
    """

    return [
        serializar_documento(documento)
        for documento in documentos
    ]