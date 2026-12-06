
import os

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import PyMongoError


load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI")
MONGODB_DB = os.getenv("MONGODB_DB")


if not MONGODB_URI or not MONGODB_DB:
    raise RuntimeError(
        "Configuração ausente: verifique MONGODB_URI e MONGODB_DB no arquivo .env"
    )


client = MongoClient(
    MONGODB_URI,
    serverSelectionTimeoutMS=5000
)

try:
    client.admin.command("ping")
except PyMongoError as error:
    client.close()
    raise RuntimeError(
        "Não foi possível conectar ao MongoDB. "
        "Verifique se o servidor está ativo e se a MONGODB_URI está correta."
    ) from error


db = client[MONGODB_DB]
