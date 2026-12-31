"""Contrato de entrada, salida y errores de la API."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

TextoIncidencia = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1000),
]
TextoRespuesta = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1000),
]


class Incidencia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texto: TextoIncidencia


class Clasificacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categoria: Literal["acceso", "facturacion", "tecnica", "otra"]
    prioridad: Literal["alta", "media", "baja"]
    respuesta: TextoRespuesta


class Salud(BaseModel):
    estado: Literal["ok"] = "ok"
    version: str
    entorno: str
    modo: str


class RespuestaClasificacion(BaseModel):
    version: str
    request_id: str
    modo: str
    resultado: Clasificacion


class DetalleError(BaseModel):
    codigo: str
    mensaje: str


class RespuestaError(BaseModel):
    version: str
    request_id: str
    error: DetalleError
