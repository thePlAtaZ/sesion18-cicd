"""Comprobación funcional reutilizable por HTTP, con la biblioteca estándar."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID


class ErrorSmoke(Exception):
    """El servicio no cumple las comprobaciones de despliegue."""


def comprobar(condicion: bool, mensaje: str) -> None:
    if not condicion:
        raise ErrorSmoke(mensaje)


def solicitar(url: str, cuerpo: dict | None = None) -> dict:
    datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
    peticion = Request(url, data=datos, headers={"Content-Type": "application/json"})
    inicio = time.perf_counter()
    try:
        respuesta = urlopen(peticion, timeout=3)
    except HTTPError as exc:
        respuesta = exc
    with respuesta:
        try:
            contenido = json.loads(respuesta.read())
        except (ValueError, UnicodeDecodeError) as exc:
            raise ErrorSmoke("La respuesta HTTP no contiene JSON válido.") from exc
        return {
            "metodo": peticion.get_method(),
            "estado": respuesta.status,
            "duracion_cliente_ms": round((time.perf_counter() - inicio) * 1000, 3),
            "request_id": respuesta.headers.get("x-request-id"),
            "respuesta": contenido,
        }


def ejecutar(url: str, version: str) -> list[dict]:
    base = url.rstrip("/")
    limite = time.monotonic() + 30
    while True:
        try:
            salud = solicitar(f"{base}/health")
            if salud["estado"] == 200:
                break
        except (URLError, TimeoutError, ConnectionError):
            pass
        if time.monotonic() >= limite:
            raise ErrorSmoke("El servicio no está sano tras esperar el arranque.")
        time.sleep(0.25)

    comprobar(salud["respuesta"].get("estado") == "ok", "La salud no indica estado ok.")
    comprobar(salud["respuesta"].get("version") == version, "Responde una versión inesperada.")
    comprobar(salud["respuesta"].get("modo") == "demo", "El smoke de CI exige modo demo.")
    valida = solicitar(f"{base}/clasificar", {"texto": "No puedo acceder a mi cuenta ficticia."})
    comprobar(valida["estado"] == 200, "La clasificación válida no devuelve 200.")
    cuerpo = valida["respuesta"]
    comprobar(cuerpo.get("version") == version, "La clasificación anuncia otra versión.")
    comprobar(cuerpo.get("modo") == "demo", "La clasificación no anuncia modo demo.")
    comprobar(cuerpo.get("request_id") == valida["request_id"], "El request_id no coincide.")
    resultado = cuerpo.get("resultado", {})
    comprobar(
        set(resultado) == {"categoria", "prioridad", "respuesta"}, "Campos de salida incorrectos."
    )
    comprobar(resultado["categoria"] == "acceso", "La demo no reconoce la incidencia de acceso.")
    comprobar(resultado["prioridad"] in {"alta", "media", "baja"}, "Prioridad no admitida.")
    comprobar(
        isinstance(resultado["respuesta"], str) and bool(resultado["respuesta"].strip()),
        "Falta la respuesta al usuario.",
    )
    invalida = solicitar(f"{base}/clasificar", {"texto": "   "})
    comprobar(invalida["estado"] == 422, "La entrada vacía no devuelve 422.")
    comprobar(
        invalida["respuesta"].get("error", {}).get("codigo") == "entrada_invalida",
        "Código de validación inesperado.",
    )
    comprobar("resultado" not in invalida["respuesta"], "Una entrada inválida tiene resultado.")
    comprobar(invalida["respuesta"].get("version") == version, "El error anuncia otra versión.")
    comprobar(
        invalida["respuesta"].get("request_id") == invalida["request_id"],
        "El error anuncia otro request_id.",
    )
    for prueba in (salud, valida, invalida):
        UUID(prueba["request_id"])
    return [salud, valida, invalida]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--salida", type=Path, default=Path("evidencias-ci/smoke.json"))
    args = parser.parse_args()
    informe = {"fecha_utc": datetime.now(UTC).isoformat(), "version_esperada": args.version}
    try:
        informe["peticiones"] = ejecutar(args.url, args.version)
        informe["resultado"] = "correcto"
    except Exception as exc:
        informe["resultado"] = "fallido"
        informe["error_tipo"] = type(exc).__name__
        informe["error"] = str(exc)
        raise SystemExit("SMOKE FALLIDO: " + str(exc)) from exc
    finally:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(
            json.dumps(informe, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print("SMOKE CORRECTO: salud, versión, clasificación y rechazo de entrada inválida.")


if __name__ == "__main__":
    main()
