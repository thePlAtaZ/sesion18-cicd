"""Cada test dispone de una aplicación y un proveedor controlado nuevos."""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import crear_app
from config import Configuracion
from proveedor import Proveedor


@pytest.fixture
def proveedor():
    doble = AsyncMock(spec=Proveedor)
    doble.clasificar.return_value = {
        "categoria": "acceso",
        "prioridad": "media",
        "respuesta": "Revisa tus credenciales ficticias.",
    }
    return doble


@pytest.fixture
def cliente(proveedor):
    api = crear_app(Configuracion(version="version-pruebas"), proveedor)
    with TestClient(api) as client:
        yield client
