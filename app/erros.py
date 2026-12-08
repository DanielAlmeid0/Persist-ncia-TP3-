
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pymongo.errors import ConnectionFailure, DuplicateKeyError, PyMongoError

from app.logging_config import obter_logger


logger = obter_logger("erros")


def resposta_erro(codigo: int, mensagem: str) -> JSONResponse:
    return JSONResponse(status_code=codigo, content={"detail": mensagem})


async def tratar_banco_indisponivel(request: Request, erro: ConnectionFailure):
    logger.error(
        "Banco indisponível em %s %s: %s",
        request.method,
        request.url.path,
        erro,
    )
    return resposta_erro(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "O banco de dados está indisponível no momento. "
        "Tente novamente em instantes.",
    )


async def tratar_duplicidade(request: Request, erro: DuplicateKeyError):
    logger.warning(
        "Registro duplicado em %s %s: %s",
        request.method,
        request.url.path,
        erro,
    )
    return resposta_erro(
        status.HTTP_409_CONFLICT,
        "Já existe um registro com esses dados.",
    )


async def tratar_erro_banco(request: Request, erro: PyMongoError):
    logger.error(
        "Erro do MongoDB em %s %s: %s",
        request.method,
        request.url.path,
        erro,
        exc_info=erro,
    )
    return resposta_erro(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "Ocorreu um erro ao acessar o banco de dados.",
    )


async def tratar_erro_inesperado(request: Request, erro: Exception):
    logger.error(
        "Erro inesperado em %s %s",
        request.method,
        request.url.path,
        exc_info=erro,
    )
    return resposta_erro(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "Ocorreu um erro interno. Tente novamente mais tarde.",
    )


def registrar_handlers(app: FastAPI):
    
    app.add_exception_handler(ConnectionFailure, tratar_banco_indisponivel)
    app.add_exception_handler(DuplicateKeyError, tratar_duplicidade)
    app.add_exception_handler(PyMongoError, tratar_erro_banco)
    app.add_exception_handler(Exception, tratar_erro_inesperado)