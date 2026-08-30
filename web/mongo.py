from django.conf import settings
from pymongo import MongoClient
from pymongo.server_api import ServerApi

_client = None


def get_client():
    global _client
    if _client is None:
        _client = MongoClient(settings.MONGODB_URI, server_api=ServerApi("1"))
    return _client


def get_db():
    return get_client()[settings.MONGODB_NAME]


def get_collection(nombre):
    return get_db()[nombre]
