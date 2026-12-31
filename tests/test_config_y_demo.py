"""Configuración por entorno y recorrido completo con el proveedor de demo."""

import pytest
from fastapi.testclient import TestClient

from app import crear_app
from config import Configuracion


def test_configuracion_por_defecto_no_necesita_claves(monkeypatch):
    for variable in (
        "APP_ENV",
        "APP_VERSION",
        "API_MODE",
        "SIMULAR_FALLO_PROVEEDOR",
        "BEDROCK_MODEL_ID",
        "AWS_REGION",
    ):
        monkeypatch.delenv(variable, raising=False)

    assert Configuracion.desde_entorno() == Configuracion()


def test_staging_lee_configuracion_externa_y_anuncia_la_version(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("APP_VERSION", "commit-ficticio-a")
    monkeypatch.setenv("API_MODE", "demo")
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)

    with TestClient(crear_app()) as cliente:
        salud = cliente.get("/health").json()
        clasificacion = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."}).json()

    assert salud["entorno"] == "staging"
    assert salud["version"] == clasificacion["version"] == "commit-ficticio-a"
    assert salud["modo"] == clasificacion["modo"] == "demo"


@pytest.mark.parametrize(
    ("variable", "valor"),
    [("APP_ENV", "inventado"), ("APP_VERSION", " "), ("API_MODE", "real")],
)
def test_configuracion_invalida_impide_arrancar(monkeypatch, variable, valor):
    # Aísla la configuración aunque la terminal tenga otros valores exportados.
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("APP_VERSION", "version-pruebas")
    monkeypatch.setenv("API_MODE", "demo")
    monkeypatch.setenv(variable, valor)

    with pytest.raises(ValueError, match=variable):
        crear_app()


@pytest.mark.parametrize(
    ("texto", "categoria", "prioridad"),
    [
        ("No puedo acceder a mi CUENTA ficticia.", "acceso", "media"),
        ("Tengo una consulta sobre una factura ficticia.", "facturacion", "baja"),
        ("El servidor tiene un fallo y nadie puede trabajar.", "tecnica", "alta"),
        ("Quiero información general.", "otra", "baja"),
    ],
    ids=["acceso", "facturacion", "tecnica", "otra"],
)
def test_demo_funciona_sin_red_ni_modelo_real(texto, categoria, prioridad):
    # Sin inyectar un doble: recorre app, validación y ProveedorDemo reales.
    with TestClient(crear_app(Configuracion())) as cliente:
        respuesta = cliente.post("/clasificar", json={"texto": texto})

    assert respuesta.status_code == 200
    assert respuesta.json()["modo"] == "demo"
    resultado = respuesta.json()["resultado"]
    assert resultado["categoria"] == categoria
    assert resultado["prioridad"] == prioridad
    assert resultado["respuesta"].startswith("Demo local:")


def test_fallo_controlado_en_staging_devuelve_502_sin_resultado():
    cfg = Configuracion(entorno="staging", simular_fallo_proveedor=True)
    with TestClient(crear_app(cfg)) as cliente:
        respuesta = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."})
    assert respuesta.status_code == 502
    assert respuesta.json()["error"]["codigo"] == "fallo_proveedor"
    assert "resultado" not in respuesta.json()


def test_inyeccion_de_fallo_se_rechaza_fuera_de_staging():
    with pytest.raises(ValueError, match="solo se admite en staging"):
        Configuracion(simular_fallo_proveedor=True)


def test_bandera_de_fallo_exige_un_booleano_explicito(monkeypatch):
    monkeypatch.setenv("SIMULAR_FALLO_PROVEEDOR", "quizas")
    with pytest.raises(ValueError, match="true o false"):
        Configuracion.desde_entorno()
