
from fastapi import APIRouter, HTTPException, Query, status

from app.analises import (
    CATALOGO,
    Analise,
    ItemCatalogo,
    SemDadosError,
    analisar_maiores_menores,
    analisar_publica_privada,
    analisar_regioes,
    analisar_series,
    analisar_ufs,
    analisar_urbana_rural,
)
from app.models.schemas import (
    DependenciaAdministrativa,
    IndicadorComparativo,
    Localizacao,
)

router = APIRouter(prefix="/analises", tags=["analises"])

def executar(funcao, *argumentos) -> Analise:
    try:
        return funcao(*argumentos)
    except SemDadosError as erro:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(erro) or "Nenhum dado encontrado para esse recorte.",
        )

@router.get("", response_model=list[ItemCatalogo])
def listar_analises():
    return CATALOGO

@router.get("/regioes", response_model=Analise)
def analise_regioes(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
):
    return executar(
        analisar_regioes,
        indicador,
        ano_referencia,
        localizacao,
        dependencia_administrativa,
    )

@router.get("/ufs", response_model=Analise)
def analise_ufs(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
    limite: int = Query(
        default=3,
        ge=1,
        le=13,
        description="Quantas UFs citar entre as maiores e entre as menores",
    ),
):
    return executar(
        analisar_ufs,
        indicador,
        ano_referencia,
        localizacao,
        dependencia_administrativa,
        limite,
    )

@router.get("/urbana-rural", response_model=Analise)
def analise_urbana_rural(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    dependencia_administrativa: DependenciaAdministrativa = "Total",
):
    return executar(
        analisar_urbana_rural,
        indicador,
        ano_referencia,
        dependencia_administrativa,
    )

@router.get("/publica-privada", response_model=Analise)
def analise_publica_privada(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
):
    return executar(
        analisar_publica_privada,
        indicador,
        ano_referencia,
        localizacao,
    )

@router.get("/series", response_model=Analise)
def analise_series(
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
):
    return executar(
        analisar_series,
        ano_referencia,
        localizacao,
        dependencia_administrativa,
    )

@router.get("/maiores-menores", response_model=Analise)
def analise_maiores_menores(
    indicador: IndicadorComparativo = "fundamental_total",
    ano_referencia: int | None = Query(default=None, ge=1900, le=2100),
    localizacao: Localizacao = "Total",
    dependencia_administrativa: DependenciaAdministrativa = "Total",
    limite: int = Query(default=5, ge=1, le=50),
):
    return executar(
        analisar_maiores_menores,
        indicador,
        ano_referencia,
        localizacao,
        dependencia_administrativa,
        limite,
    )
