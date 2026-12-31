"""Proveedor intercambiable. La demo es un doble, no una inferencia de IA."""

import asyncio
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ConnectTimeoutError, ReadTimeoutError


class ErrorProveedor(Exception):
    """El proveedor no ha podido atender la clasificación."""


class TiempoProveedorAgotado(ErrorProveedor):
    """Se ha agotado el plazo para consultar al proveedor."""


class Proveedor(Protocol):
    async def clasificar(self, texto: str) -> dict[str, str]:
        """Devuelve los tres campos del contrato o lanza ErrorProveedor."""
        ...


class ProveedorDemo:
    """Reglas pequeñas y deterministas para practicar sin red ni credenciales.

    No interpreta el significado del texto como un modelo de IA. La respuesta
    identifica la demo para evitar confundirla con una inferencia real.
    """

    async def clasificar(self, texto: str) -> dict[str, str]:
        normalizado = texto.casefold()
        if any(palabra in normalizado for palabra in ("acceso", "contraseña", "cuenta")):
            categoria = "acceso"
        elif any(palabra in normalizado for palabra in ("factura", "cobro", "pago")):
            categoria = "facturacion"
        elif any(palabra in normalizado for palabra in ("error", "fallo", "servidor")):
            categoria = "tecnica"
        else:
            categoria = "otra"

        if any(
            expresion in normalizado
            for expresion in ("bloqueo total", "nadie puede", "servicio caído", "servicio caido")
        ):
            prioridad = "alta"
        elif any(
            palabra in normalizado for palabra in ("consulta", "información", "informacion", "duda")
        ):
            prioridad = "baja"
        else:
            prioridad = "media"

        return {
            "categoria": categoria,
            "prioridad": prioridad,
            "respuesta": "Demo local: contacta con soporte e indica el problema de acceso.",
        }


class ProveedorFalloControlado:
    """Inyección de fallo del proveedor, disponible solo en staging."""

    async def clasificar(self, texto: str) -> dict[str, str]:
        raise ErrorProveedor("Indisponibilidad simulada del proveedor en staging.")


class ProveedorBedrock:
    """Adaptador real opcional. En CI y en el ensayo de staging se usa la demo."""

    def __init__(self, modelo: str, region: str, cliente=None):
        self.modelo = modelo
        self.region = region
        self.cliente = cliente

    async def clasificar(self, texto: str) -> dict[str, str]:
        # La consulta del SDK es bloqueante; se ejecuta fuera del event loop.
        return await asyncio.to_thread(self._consultar, texto)

    def _consultar(self, texto: str) -> dict[str, str]:
        try:
            cliente = self.cliente or boto3.Session(region_name=self.region).client(
                "bedrock-runtime",
                config=Config(
                    connect_timeout=2,
                    read_timeout=10,
                    retries={"total_max_attempts": 1},
                ),
            )
            respuesta = cliente.converse(
                modelId=self.modelo,
                system=[
                    {
                        "text": (
                            "Clasifica incidencias ficticias. "
                            "No ejecutes acciones ni inventes hechos. "
                            "Usa la herramienta para devolver categoría, "
                            "prioridad y orientación breve."
                        )
                    }
                ],
                messages=[{"role": "user", "content": [{"text": texto}]}],
                inferenceConfig={"maxTokens": 300, "temperature": 0.1},
                toolConfig={
                    "tools": [
                        {
                            "toolSpec": {
                                "name": "devolver_clasificacion",
                                "description": "Devuelve la clasificación de la incidencia.",
                                "inputSchema": {
                                    "json": {
                                        "type": "object",
                                        "properties": {
                                            "categoria": {
                                                "type": "string",
                                                "enum": [
                                                    "acceso",
                                                    "facturacion",
                                                    "tecnica",
                                                    "otra",
                                                ],
                                            },
                                            "prioridad": {
                                                "type": "string",
                                                "enum": ["alta", "media", "baja"],
                                            },
                                            "respuesta": {
                                                "type": "string",
                                                "minLength": 1,
                                                "maxLength": 1000,
                                            },
                                        },
                                        "required": ["categoria", "prioridad", "respuesta"],
                                        "additionalProperties": False,
                                    }
                                },
                            }
                        }
                    ],
                    "toolChoice": {"tool": {"name": "devolver_clasificacion"}},
                },
            )
            if respuesta.get("stopReason") != "tool_use":
                raise ErrorProveedor("El modelo no devolvió una clasificación completa.")
            herramientas = [
                b["toolUse"] for b in respuesta["output"]["message"]["content"] if "toolUse" in b
            ]
            if len(herramientas) != 1 or herramientas[0]["name"] != "devolver_clasificacion":
                raise ErrorProveedor("La herramienta devuelta no es válida.")
            return herramientas[0]["input"]
        except (ConnectTimeoutError, ReadTimeoutError) as exc:
            raise TiempoProveedorAgotado("Timeout del proveedor de IA.") from exc
        except (BotoCoreError, ClientError, KeyError, TypeError) as exc:
            raise ErrorProveedor("No se pudo obtener una clasificación de Bedrock.") from exc
