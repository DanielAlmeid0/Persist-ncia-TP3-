import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from app.database import db
from app.models.schemas import (
    ComparativoResponse,
    DependenciaAdministrativa,
    IndicadorComparativo,
    Localizacao,
    MunicipioResponse,
)
from app.routers.principais import converter_resposta


router = APIRouter(prefix="/consultas", tags=["consultas"])



CAMPOS_INDICADOR = {
    "fundamental_total": "ensino_fundamental.total",
    "anos_iniciais": "ensino_fundamental.anos_iniciais",
    "anos_finais": "ensino_fundamental.anos_finais",
    "medio_total": "ensino_medio.total",
}

RegiaoNome = Literal["Norte", "Nordeste", "Sudeste", "Sul", "Centro-Oeste"]

FUSO_BRASILIA = timezone(timedelta(hours=-3))

CampoData = Literal["criado_em", "atualizado_em"]


class ResultadoTaxa(BaseModel):
    codigo_ibge: int
    nome: str | None = None
    uf_sigla: str | None = None
    ano_referencia: int
    localizacao: str
    dependencia_administrativa: str
    indicador: str
    valor: float



def condicao_texto(texto: str) -> dict:
    
    return {"$regex": re.escape(texto), "$options": "i"}


def montar_filtro_municipios(
    nome: str | None,
    siglas: list[str] | None,
    excluir_sigla: str | None,
    regiao: str | None,
) -> dict:
    condicoes = []

    if nome:
        condicoes.append({"nome": condicao_texto(nome)})

    if siglas:
        condicoes.append({"uf_sigla": {"$in": siglas}})

    if excluir_sigla:
        condicoes.append({"uf_sigla": {"$ne": excluir_sigla}})

    if regiao:
        condicoes.append({"regiao_nome": regiao})

    return {"$and": condicoes} if condicoes else {}


def montar_filtro_taxas(
    campo: str,
    maior_que: float | None,
    maior_ou_igual: float | None,
    menor_que: float | None,
    menor_ou_igual: float | None,
    ano_referencia: int | None,
    localizacao: str,
    dependencia: str | None,
    dependencia_diferente_de: str | None,
    codigos_municipios: list[int] | None,
) -> dict:
    criterios = {}

    if maior_que is not None:
        criterios["$gt"] = maior_que

    if maior_ou_igual is not None:
        criterios["$gte"] = maior_ou_igual

    if menor_que is not None:
        criterios["$lt"] = menor_que

    if menor_ou_igual is not None:
        criterios["$lte"] = menor_ou_igual

   
    if not criterios:
        criterios["$exists"] = True

    condicoes = [
        {"localizacao": localizacao},
        {campo: criterios},
    ]

   
    if dependencia is None and dependencia_diferente_de is None:
        dependencia = "Total"

    if dependencia is not None:
        condicoes.append({"dependencia_administrativa": dependencia})

    if dependencia_diferente_de is not None:
        condicoes.append(
            {"dependencia_administrativa": {"$ne": dependencia_diferente_de}}
        )

    if ano_referencia is not None:
        condicoes.append({"ano_referencia": ano_referencia})

    if codigos_municipios is not None:
        condicoes.append({"municipio_codigo_ibge": {"$in": codigos_municipios}})

    return {"$and": condicoes}


def montar_filtro_comparativos(
    busca: str | None,
    indicadores: list[str] | None,
    ano_a_partir_de: int | None,
    ano_ate: int | None,
    municipio_codigo: int | None,
) -> dict:
    condicoes = []

    if busca:
        padrao = condicao_texto(busca)
        condicoes.append({"$or": [{"nome": padrao}, {"descricao": padrao}]})

    if indicadores:
        condicoes.append({"indicador": {"$in": indicadores}})

    if ano_a_partir_de is not None:
        condicoes.append({"ano_inicio": {"$gte": ano_a_partir_de}})

    if ano_ate is not None:
        condicoes.append({"ano_fim": {"$lte": ano_ate}})

    if municipio_codigo is not None:
       
        condicoes.append({"municipios_codigos": municipio_codigo})

    return {"$and": condicoes} if condicoes else {}


def montar_intervalo_datas(
    data_inicial: date | None,
    data_final: date | None,
) -> dict:
    """
    Monta o critério com $gte e $lte. As duas datas são inclusivas:
    a inicial vale desde 00:00 e a final até 23:59:59.999.
    """
    if data_inicial is None and data_final is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Informe data_inicial, data_final ou as duas.",
        )

    if (
        data_inicial is not None
        and data_final is not None
        and data_inicial > data_final
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A data inicial não pode ser maior que a data final.",
        )

    criterio = {}

    if data_inicial is not None:
        criterio["$gte"] = datetime.combine(
            data_inicial, time.min, tzinfo=FUSO_BRASILIA
        )

    if data_final is not None:
        criterio["$lte"] = datetime.combine(
            data_final, time(23, 59, 59, 999000), tzinfo=FUSO_BRASILIA
        )

    return criterio


def obter_valor(documento: dict, campo: str):
    
    valor = documento

    for parte in campo.split("."):
        valor = valor[parte]

    return valor


def normalizar_siglas(ufs: list[str]) -> list[str]:
    
    siglas = sorted({uf.strip().upper() for uf in ufs})

    invalidas = [s for s in siglas if len(s) != 2 or not s.isalpha()]

    if invalidas:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Siglas de UF inválidas: {invalidas}",
        )

    existentes = set(db["ufs"].distinct("sigla", {"sigla": {"$in": siglas}}))
    inexistentes = sorted(set(siglas) - existentes)

    if inexistentes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"UFs inexistentes: {inexistentes}",
        )

    return siglas




@router.get("/municipios", response_model=list[MunicipioResponse])
def buscar_municipios(
    nome: str | None = Query(default=None, min_length=2, max_length=100),
    ufs: list[str] | None = Query(
        default=None,
        description="Uma ou mais siglas. Ex.: ufs=CE&ufs=PE",
    ),
    excluir_uf: str | None = Query(default=None, min_length=2, max_length=2),
    regiao: RegiaoNome | None = None,
    limite: int = Query(default=50, ge=1, le=500),
):
    
    siglas = normalizar_siglas(ufs) if ufs else None
    excluir = normalizar_siglas([excluir_uf])[0] if excluir_uf else None

    filtro = montar_filtro_municipios(nome, siglas, excluir, regiao)

    documentos = (
        db["municipios"]
        .find(filtro)
        .sort([("nome", 1), ("uf_sigla", 1)])
        .limit(limite)
    )

    return [
        converter_resposta(MunicipioResponse, documento)
        for documento in documentos
    ]


@router.get("/taxas", response_model=list[ResultadoTaxa])
def consultar_taxas(
    indicador: IndicadorComparativo = "fundamental_total",
    maior_que: float | None = Query(default=None, ge=0, le=100),
    maior_ou_igual: float | None = Query(default=None, ge=0, le=100),
    menor_que: float | None = Query(default=None, ge=0, le=100),
    menor_ou_igual: float | None = Query(default=None, ge=0, le=100),
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa | None = None,
    dependencia_diferente_de: DependenciaAdministrativa | None = None,
    ufs: list[str] | None = Query(
        default=None,
        description="Uma ou mais siglas. Ex.: ufs=CE&ufs=PE",
    ),
    limite: int = Query(default=50, ge=1, le=500),
):
    
    if (
        dependencia_administrativa is not None
        and dependencia_administrativa == dependencia_diferente_de
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="dependencia_administrativa e dependencia_diferente_de "
                   "não podem ser iguais.",
        )

    campo = CAMPOS_INDICADOR[indicador]

    codigos = None
    if ufs:
        siglas = normalizar_siglas(ufs)
        codigos = db["municipios"].distinct(
            "codigo_ibge",
            {"uf_sigla": {"$in": siglas}},
        )

    filtro = montar_filtro_taxas(
        campo,
        maior_que,
        maior_ou_igual,
        menor_que,
        menor_ou_igual,
        ano_referencia,
        localizacao,
        dependencia_administrativa,
        dependencia_diferente_de,
        codigos,
    )

    taxas = list(
        db["taxas_tdi"]
        .find(filtro)
        .sort(campo, -1)
        .limit(limite)
    )

    codigos_encontrados = {taxa["municipio_codigo_ibge"] for taxa in taxas}

    municipios = {
        municipio["codigo_ibge"]: municipio
        for municipio in db["municipios"].find(
            {"codigo_ibge": {"$in": list(codigos_encontrados)}},
            {"codigo_ibge": 1, "nome": 1, "uf_sigla": 1},
        )
    }

    resultados = []

    for taxa in taxas:
        municipio = municipios.get(taxa["municipio_codigo_ibge"], {})

        resultados.append(
            ResultadoTaxa(
                codigo_ibge=taxa["municipio_codigo_ibge"],
                nome=municipio.get("nome"),
                uf_sigla=municipio.get("uf_sigla"),
                ano_referencia=taxa["ano_referencia"],
                localizacao=taxa["localizacao"],
                dependencia_administrativa=taxa["dependencia_administrativa"],
                indicador=indicador,
                valor=obter_valor(taxa, campo),
            )
        )

    return resultados


@router.get("/comparativos", response_model=list[ComparativoResponse])
def buscar_comparativos(
    busca: str | None = Query(
        default=None,
        min_length=2,
        max_length=100,
        description="Texto procurado no nome OU na descrição ($or + $regex)",
    ),
    indicadores: list[IndicadorComparativo] | None = Query(default=None),
    ano_a_partir_de: int | None = Query(default=None, ge=1900, le=2100),
    ano_ate: int | None = Query(default=None, ge=1900, le=2100),
    municipio_codigo: int | None = Query(
        default=None, ge=1000000, le=9999999
    ),
    limite: int = Query(default=50, ge=1, le=500),
):
    
    filtro = montar_filtro_comparativos(
        busca,
        indicadores,
        ano_a_partir_de,
        ano_ate,
        municipio_codigo,
    )

    documentos = db["comparativos"].find(filtro).limit(limite)

    return [
        converter_resposta(ComparativoResponse, documento)
        for documento in documentos
    ]


@router.get("/comparativos/por-data", response_model=list[ComparativoResponse])
def buscar_comparativos_por_data(
    data_inicial: date | None = Query(
        default=None,
        description="Início do intervalo, inclusive (AAAA-MM-DD)",
    ),
    data_final: date | None = Query(
        default=None,
        description="Fim do intervalo, inclusive (AAAA-MM-DD)",
    ),
    campo: CampoData = "criado_em",
    limite: int = Query(default=50, ge=1, le=500),
):
    """
    Comparativos criados (ou atualizados) dentro de um intervalo de datas,
    com $gte e $lte. As datas são do horário de Brasília (UTC-3);
    o banco guarda em UTC. O mais recente vem primeiro.
    A data da aplicação é criado_em; ano_referencia não é data.
    """
    criterio = montar_intervalo_datas(data_inicial, data_final)

    documentos = (
        db["comparativos"]
        .find({campo: criterio})
        .sort(campo, -1)
        .limit(limite)
    )

    return [
        converter_resposta(ComparativoResponse, documento)
        for documento in documentos
    ]