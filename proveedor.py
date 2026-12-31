"""Proveedor intercambiable. La demo es un doble, no una inferencia de IA."""

from typing import Protocol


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
            "respuesta": "Demo local: revisa la incidencia con el equipo de soporte.",
        }


class ProveedorFalloControlado:
    """Inyección de fallo del proveedor, disponible solo en staging."""

    async def clasificar(self, texto: str) -> dict[str, str]:
        raise ErrorProveedor("Indisponibilidad simulada del proveedor en staging.")
