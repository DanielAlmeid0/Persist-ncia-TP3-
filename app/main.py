from fastapi import FastAPI

from app.routers.principais import router as principais_router


app = FastAPI(
    title="API TDI - Taxa de Distorção Idade-Série",
    description=(
        "API com dados abertos do INEP, "
        "utilizando MongoDB, PyMongo e FastAPI."
    ),
    version="0.1.0",
)

app.include_router(principais_router)


@app.get("/", tags=["Geral"])
def inicio():
    return {
        "mensagem": "API TDI funcionando!",
        "documentacao": "/docs",
        "versao": "0.1.0",
    }