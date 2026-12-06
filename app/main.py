from fastapi import FastAPI

from app.database import db 

app = FastAPI(
    title="API TDI - Taxa de Distorção Idade-Série",
    description="API com dados abertos do INEP (TDI por município), MongoDB e FastAPI.",
    version="0.1.0",
)