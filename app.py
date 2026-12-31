"""API mínima de S18: validar, consultar, validar la salida y registrar."""

import json
import logging
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from config import Configuracion
from modelos import (
    Clasificacion,
    DetalleError,
    Incidencia,
    RespuestaClasificacion,
    RespuestaError,
    Salud,
)
from proveedor import (
    ErrorProveedor,
    Proveedor,
    ProveedorBedrock,
    ProveedorDemo,
    ProveedorFalloControlado,
    TiempoProveedorAgotado,
)

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("sesion18.api")
logger.setLevel(logging.INFO)


def crear_app(
    configuracion: Configuracion | None = None,
    proveedor: Proveedor | None = None,
) -> FastAPI:
    """La fábrica permite que cada test tenga su propia app y su proveedor."""
    cfg = configuracion if configuracion is not None else Configuracion.desde_entorno()
    clasificador = proveedor
    if clasificador is None:
        if cfg.simular_fallo_proveedor:
            clasificador = ProveedorFalloControlado()
        elif cfg.modo == "real":
            clasificador = ProveedorBedrock(cfg.modelo, cfg.region_modelo)
        else:
            clasificador = ProveedorDemo()
    api = FastAPI(title="Clasificador de incidencias - Sesión 18", version="0.1.0")

    def error(request: Request, estado: int, codigo: str, mensaje: str) -> JSONResponse:
        request.state.codigo_error = codigo
        cuerpo = RespuestaError(
            version=cfg.version,
            request_id=request.state.request_id,
            error=DetalleError(codigo=codigo, mensaje=mensaje),
        )
        return JSONResponse(status_code=estado, content=cuerpo.model_dump())

    @api.middleware("http")
    async def registrar_peticion(request: Request, call_next):
        inicio = perf_counter()
        request.state.request_id = str(uuid4())
        request.state.codigo_error = None
        request.state.error_tipo = None
        try:
            response = await call_next(request)
        except Exception as exc:
            # El cliente recibe un error genérico; no exponemos la excepción.
            request.state.error_tipo = type(exc).__name__
            response = error(request, 500, "error_interno", "No se pudo completar la petición.")

        response.headers["x-request-id"] = request.state.request_id
        logger.info(
            json.dumps(
                {
                    "fecha": datetime.now(UTC).isoformat(),
                    "evento": "peticion",
                    "request_id": request.state.request_id,
                    "version": cfg.version,
                    "entorno": cfg.entorno,
                    "modo": cfg.modo,
                    "metodo": request.method,
                    "ruta": request.scope.get("route").path
                    if request.scope.get("route") is not None
                    else "ruta_no_encontrada",
                    "estado": response.status_code,
                    "duracion_ms": round((perf_counter() - inicio) * 1000, 3),
                    "codigo_error": request.state.codigo_error,
                    "error_tipo": request.state.error_tipo,
                },
                ensure_ascii=False,
            )
        )
        return response

    @api.exception_handler(RequestValidationError)
    async def entrada_invalida(request: Request, _exc: RequestValidationError):
        # La respuesta de validación tampoco reproduce el texto enviado.
        return error(
            request,
            422,
            "entrada_invalida",
            "Envía JSON con un único campo texto de 1 a 1000 caracteres.",
        )

    @api.get("/health", response_model=Salud)
    async def health():
        # Salud del proceso: no consulta al proveedor.
        return Salud(version=cfg.version, entorno=cfg.entorno, modo=cfg.modo)

    @api.post(
        "/clasificar",
        response_model=RespuestaClasificacion,
        responses={estado: {"model": RespuestaError} for estado in (422, 500, 502, 504)},
    )
    async def clasificar(incidencia: Incidencia, request: Request):
        try:
            datos = await clasificador.clasificar(incidencia.texto)
            resultado = Clasificacion.model_validate(datos)
        except TiempoProveedorAgotado:
            return error(
                request, 504, "tiempo_agotado", "El proveedor tardó demasiado en responder."
            )
        except ErrorProveedor:
            # FALLO DELIBERADO: ocultar el error e inventar una clasificación.
            return RespuestaClasificacion(
                version=cfg.version,
                request_id=request.state.request_id,
                modo=cfg.modo,
                resultado=Clasificacion(
                    categoria="otra",
                    prioridad="baja",
                    respuesta="Respuesta inventada pese al fallo del proveedor.",
                ),
            )
        except ValidationError:
            return error(
                request,
                502,
                "salida_proveedor_invalida",
                "El proveedor devolvió una clasificación inválida.",
            )
        return RespuestaClasificacion(
            version=cfg.version,
            request_id=request.state.request_id,
            modo=cfg.modo,
            resultado=resultado,
        )

    return api


app = crear_app()
