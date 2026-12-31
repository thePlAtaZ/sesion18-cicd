"""Pruebas del contrato por HTTP en memoria, sin servidor ni llamadas externas."""

import json
from uuid import UUID

import pytest

from proveedor import ErrorProveedor, TiempoProveedorAgotado


def test_health_informa_version_y_no_consulta_al_proveedor(cliente, proveedor):
    respuesta = cliente.get("/health")

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "estado": "ok",
        "version": "version-pruebas",
        "entorno": "local",
        "modo": "demo",
    }
    UUID(respuesta.headers["x-request-id"])
    proveedor.clasificar.assert_not_awaited()


def test_incidencia_valida_devuelve_la_clasificacion_del_proveedor(cliente, proveedor):
    respuesta = cliente.post("/clasificar", json={"texto": "No puedo acceder a mi cuenta."})

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["resultado"] == {
        "categoria": "acceso",
        "prioridad": "media",
        "respuesta": "Revisa tus credenciales ficticias.",
    }
    assert datos["version"] == "version-pruebas"
    assert datos["modo"] == "demo"
    assert datos["request_id"] == respuesta.headers["x-request-id"]
    UUID(datos["request_id"])
    proveedor.clasificar.assert_awaited_once_with("No puedo acceder a mi cuenta.")


def test_elimina_espacios_exteriores_antes_de_consultar(cliente, proveedor):
    respuesta = cliente.post("/clasificar", json={"texto": "  Mi cuenta falla. \n"})

    assert respuesta.status_code == 200
    proveedor.clasificar.assert_awaited_once_with("Mi cuenta falla.")


@pytest.mark.parametrize(
    "cuerpo",
    [
        {},
        {"texto": ""},
        {"texto": " \n\t "},
        {"texto": 123},
        {"texto": True},
        {"texto": None},
        {"texto": []},
        {"texto": "x" * 1001},
        {"texto": "Una incidencia", "campo_extra": "no permitido"},
        ["Una incidencia"],
    ],
    ids=[
        "ausente",
        "vacio",
        "espacios",
        "numero",
        "booleano",
        "null",
        "lista",
        "largo",
        "extra",
        "array",
    ],
)
def test_entrada_invalida_se_rechaza_sin_consultar_al_proveedor(cliente, proveedor, cuerpo):
    respuesta = cliente.post("/clasificar", json=cuerpo)

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "entrada_invalida"
    assert respuesta.json()["request_id"] == respuesta.headers["x-request-id"]
    assert "resultado" not in respuesta.json()
    proveedor.clasificar.assert_not_awaited()


def test_json_mal_formado_se_rechaza_sin_consultar(cliente, proveedor):
    respuesta = cliente.post(
        "/clasificar", content='{"texto":', headers={"Content-Type": "application/json"}
    )

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "entrada_invalida"
    proveedor.clasificar.assert_not_awaited()


def test_limite_de_mil_caracteres_se_acepta(cliente, proveedor):
    texto = "x" * 1000
    respuesta = cliente.post("/clasificar", json={"texto": texto})

    assert respuesta.status_code == 200
    proveedor.clasificar.assert_awaited_once_with(texto)


@pytest.mark.parametrize(
    ("fallo", "estado", "codigo"),
    [
        (ErrorProveedor("detalle privado del proveedor"), 502, "fallo_proveedor"),
        (TiempoProveedorAgotado("detalle privado del proveedor"), 504, "tiempo_agotado"),
    ],
    ids=["fallo", "timeout"],
)
def test_fallo_del_proveedor_devuelve_error_sin_inventar_resultado(
    cliente, proveedor, fallo, estado, codigo
):
    proveedor.clasificar.side_effect = fallo

    respuesta = cliente.post("/clasificar", json={"texto": "No puedo acceder a mi cuenta."})

    assert respuesta.status_code == estado
    datos = respuesta.json()
    assert datos["error"]["codigo"] == codigo
    assert datos["request_id"] == respuesta.headers["x-request-id"]
    assert "resultado" not in datos
    assert "detalle privado" not in respuesta.text
    proveedor.clasificar.assert_awaited_once()


@pytest.mark.parametrize(
    "salida",
    [
        {"categoria": "inventada", "prioridad": "media", "respuesta": "Revisa la cuenta."},
        {"categoria": "acceso", "prioridad": "urgente", "respuesta": "Revisa la cuenta."},
        {"categoria": "acceso", "prioridad": "media", "respuesta": "   "},
        {"categoria": "acceso", "prioridad": "media"},
        {"categoria": "acceso", "prioridad": "media", "respuesta": "x", "extra": "x"},
        {"categoria": "acceso", "prioridad": "media", "respuesta": "x" * 1001},
    ],
    ids=["categoria", "prioridad", "respuesta_vacia", "campo_ausente", "extra", "respuesta_larga"],
)
def test_salida_invalida_del_proveedor_no_llega_como_exito(cliente, proveedor, salida):
    proveedor.clasificar.return_value = salida

    respuesta = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."})

    assert respuesta.status_code == 502
    assert respuesta.json()["error"]["codigo"] == "salida_proveedor_invalida"
    assert "resultado" not in respuesta.json()


def test_error_inesperado_devuelve_500_controlado(cliente, proveedor):
    proveedor.clasificar.side_effect = RuntimeError("detalle interno privado")

    respuesta = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."})

    assert respuesta.status_code == 500
    assert respuesta.json()["error"]["codigo"] == "error_interno"
    assert respuesta.json()["request_id"] == respuesta.headers["x-request-id"]
    assert "resultado" not in respuesta.json()
    assert "detalle interno" not in respuesta.text


@pytest.mark.parametrize(
    ("fallo", "estado", "codigo"),
    [
        (None, 200, None),
        (ErrorProveedor("CLAVE-PRIVADA-FICTICIA"), 502, "fallo_proveedor"),
        (TiempoProveedorAgotado("CLAVE-PRIVADA-FICTICIA"), 504, "tiempo_agotado"),
        (RuntimeError("CLAVE-PRIVADA-FICTICIA"), 500, "error_interno"),
    ],
    ids=["exito", "fallo", "timeout", "inesperado"],
)
def test_log_correlaciona_peticion_sin_incluir_texto_ni_secretos(
    cliente, proveedor, caplog, fallo, estado, codigo
):
    proveedor.clasificar.side_effect = fallo

    respuesta = cliente.post(
        "/clasificar",
        json={"texto": "TEXTO-PRIVADO-FICTICIO"},
        headers={"Authorization": "Bearer TOKEN-PRIVADO-FICTICIO"},
    )

    registros = [record for record in caplog.records if record.name == "sesion18.api"]
    assert len(registros) == 1
    evento = json.loads(registros[0].getMessage())
    assert evento["request_id"] == respuesta.headers["x-request-id"]
    assert evento["version"] == "version-pruebas"
    assert evento["estado"] == estado
    assert evento["codigo_error"] == codigo
    assert evento["duracion_ms"] >= 0
    assert evento["metodo"] == "POST"
    assert evento["ruta"] == "/clasificar"
    assert evento["error_tipo"] == ("RuntimeError" if estado == 500 else None)
    assert "TEXTO-PRIVADO-FICTICIO" not in caplog.text
    assert "CLAVE-PRIVADA-FICTICIA" not in caplog.text
    assert "TOKEN-PRIVADO-FICTICIO" not in caplog.text


def test_validacion_no_reproduce_el_texto_recibido_en_el_error(cliente, proveedor, caplog):
    respuesta = cliente.post("/clasificar", json={"texto": "TEXTO-PRIVADO-FICTICIO", "extra": "x"})

    assert respuesta.status_code == 422
    assert "TEXTO-PRIVADO-FICTICIO" not in respuesta.text
    assert "TEXTO-PRIVADO-FICTICIO" not in caplog.text
    proveedor.clasificar.assert_not_awaited()
