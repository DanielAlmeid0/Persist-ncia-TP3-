import logging
import time

from fastapi import FastAPI, Request

from app.erros import registrar_handlers
from app.logging_config import configurar_logging, obter_logger

from app.routers.principais import router as principais_router
from app.routers.taxas_comparativos import (
    router_comparativos,
    router_taxas,
)
from app.routers.consultas import router as consultas_router
from app.routers.agregacoes import router as agregacoes_router
from app.routers.relacionamentos import router as relacionamentos_router
from app.routers.estatisticas import router as estatisticas_router
from app.routers.analises import router as analises_router

configurar_logging()
logger = obter_logger("api")


app = FastAPI(
    title="API TDI - Taxa de Distorção Idade-Série",
    description=(
        "API com dados abertos do INEP, "
        "utilizando MongoDB, PyMongo e FastAPI."
    ),
    version="0.1.0",
)

registrar_handlers(app)

app.include_router(principais_router)
app.include_router(router_taxas)
app.include_router(router_comparativos)
app.include_router(consultas_router)
app.include_router(agregacoes_router)
app.include_router(relacionamentos_router)
app.include_router(estatisticas_router)
app.include_router(analises_router)


@app.middleware("http")
async def registrar_requisicoes(request: Request, call_next):
    inicio = time.perf_counter()

    try:
        resposta = await call_next(request)
    except Exception:
        
        duracao = (time.perf_counter() - inicio) * 1000
        logger.error(
            "%s %s -> erro não tratado (%.0f ms)",
            request.method,
            request.url.path,
            duracao,
        )
        raise

    duracao = (time.perf_counter() - inicio) * 1000

    if resposta.status_code >= 500:
        nivel = logging.ERROR
    elif resposta.status_code >= 400:
        nivel = logging.WARNING
    else:
        nivel = logging.INFO

    logger.log(
        nivel,
        "%s %s -> %s (%.0f ms)",
        request.method,
        request.url.path,
        resposta.status_code,
        duracao,
    )

    return resposta


@app.get("/", tags=["Geral"])
def inicio():
    return {
        "mensagem": "API TDI funcionando!",
        "documentacao": "/docs",
        "versao": "0.1.0",
    }