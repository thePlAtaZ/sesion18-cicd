"""El adaptador real se prueba con respuestas del SDK simuladas, sin consumir IA."""

from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from fastapi.testclient import TestClient

from app import crear_app
from config import Configuracion
from proveedor import ProveedorBedrock


def cliente_con_respuesta(respuesta=None, fallo=None):
    sdk = Mock()
    sdk.converse.return_value = respuesta
    sdk.converse.side_effect = fallo
    proveedor = ProveedorBedrock("modelo-ficticio", "eu-north-1", cliente=sdk)
    cfg = Configuracion(modo="real", modelo="modelo-ficticio", region_modelo="eu-north-1")
    return TestClient(crear_app(cfg, proveedor)), sdk


def test_adaptador_real_valida_y_devuelve_la_herramienta_del_sdk():
    resultado = {"categoria": "acceso", "prioridad": "media", "respuesta": "Revisa la cuenta."}
    respuesta = {
        "stopReason": "tool_use",
        "output": {
            "message": {
                "content": [{"toolUse": {"name": "devolver_clasificacion", "input": resultado}}]
            }
        },
    }
    cliente, sdk = cliente_con_respuesta(respuesta)
    with cliente:
        salida = cliente.post("/clasificar", json={"texto": "Mi cuenta ficticia falla."})
    assert salida.status_code == 200
    assert salida.json()["modo"] == "real"
    assert salida.json()["resultado"] == resultado
    assert sdk.converse.call_args.kwargs["modelId"] == "modelo-ficticio"


@pytest.mark.parametrize(
    "respuesta",
    [
        {},
        {"stopReason": "max_tokens"},
        {"stopReason": "tool_use", "output": {"message": {"content": []}}},
    ],
)
def test_respuesta_incompleta_del_sdk_produce_502(respuesta):
    cliente, _ = cliente_con_respuesta(respuesta)
    with cliente:
        salida = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."})
    assert salida.status_code == 502
    assert "resultado" not in salida.json()


@pytest.mark.parametrize(
    ("fallo", "estado"),
    [
        (ReadTimeoutError(endpoint_url="https://bedrock.invalid"), 504),
        (
            ClientError(
                {"Error": {"Code": "ServiceUnavailableException", "Message": "detalle privado"}},
                "Converse",
            ),
            502,
        ),
    ],
)
def test_errores_del_sdk_se_traducen_sin_exponer_detalles(fallo, estado):
    cliente, _ = cliente_con_respuesta(fallo=fallo)
    with cliente:
        salida = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."})
    assert salida.status_code == estado
    assert "detalle privado" not in salida.text
    assert "resultado" not in salida.json()
