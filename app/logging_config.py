
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


NOME_LOGGER = "tdi"
PASTA_LOGS = Path(__file__).resolve().parent.parent / "logs"
FORMATO = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def configurar_logging() -> logging.Logger:
    
    logger = logging.getLogger(NOME_LOGGER)

    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    formato = logging.Formatter(FORMATO)

    console = logging.StreamHandler()
    console.setFormatter(formato)
    logger.addHandler(console)

    try:
        PASTA_LOGS.mkdir(exist_ok=True)
        arquivo = RotatingFileHandler(
            PASTA_LOGS / "api.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        arquivo.setFormatter(formato)
        logger.addHandler(arquivo)
    except OSError as erro:
        logger.warning("Não foi possível criar o arquivo de log: %s", erro)

    return logger


def obter_logger(nome: str) -> logging.Logger:
    """Devolve um logger filho do principal, por exemplo obter_logger('taxas')."""
    return logging.getLogger(f"{NOME_LOGGER}.{nome}")