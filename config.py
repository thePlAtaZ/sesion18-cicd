"""Configuración externa: cada entorno puede ejecutar el mismo código."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Configuracion:
    entorno: str = "local"
    version: str = "desarrollo-local"
    modo: str = "demo"
    simular_fallo_proveedor: bool = False

    def __post_init__(self) -> None:
        if self.entorno not in {"local", "staging"}:
            raise ValueError("APP_ENV debe ser local o staging.")
        if not self.version.strip() or len(self.version) > 128:
            raise ValueError("APP_VERSION debe tener entre 1 y 128 caracteres.")
        if self.modo != "demo":
            raise ValueError("Este primer paso solo implementa API_MODE=demo.")
        if self.simular_fallo_proveedor and self.entorno != "staging":
            raise ValueError("SIMULAR_FALLO_PROVEEDOR solo se admite en staging.")

    @classmethod
    def desde_entorno(cls) -> "Configuracion":
        fallo = os.environ.get("SIMULAR_FALLO_PROVEEDOR", "false").strip().lower()
        if fallo not in {"true", "false"}:
            raise ValueError("SIMULAR_FALLO_PROVEEDOR debe ser true o false.")
        return cls(
            entorno=os.environ.get("APP_ENV", "local").strip(),
            version=os.environ.get("APP_VERSION", "desarrollo-local").strip(),
            modo=os.environ.get("API_MODE", "demo").strip(),
            simular_fallo_proveedor=fallo == "true",
        )
