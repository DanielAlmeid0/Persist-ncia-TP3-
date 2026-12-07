from fastapi import FastAPI

from app.routers.principais import router as principais_router
from app.routers.taxas_comparativos import (
    router_comparativos,
    router_taxas,
)


app = FastAPI(
    title="API TDI - Taxa de Distorção Idade-Série",
    description=(
        "API com dados abertos do INEP, "
        "utilizando MongoDB, PyMongo e FastAPI."
    ),
    version="0.1.0",
)

app.include_router(principais_router)
app.include_router(router_taxas)
app.include_router(router_comparativos)


@app.get("/", tags=["Geral"])
def inicio():
    return {
        "mensagem": "API TDI funcionando!",
        "documentacao": "/docs",
        "versao": "0.1.0",
    }