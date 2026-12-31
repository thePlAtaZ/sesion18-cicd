"""Configuración externa: cada entorno puede ejecutar el mismo código."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Configuracion:
    entorno: str = "local"
    version: str = "desarrollo-local"
    modo: str = "demo"
    simular_fallo_proveedor: bool = False
    modelo: str = ""
    region_modelo: str = ""

    def __post_init__(self) -> None:
        if self.entorno not in {"local", "staging"}:
            raise ValueError("APP_ENV debe ser local o staging.")
        if not self.version.strip() or len(self.version) > 128:
            raise ValueError("APP_VERSION debe tener entre 1 y 128 caracteres.")
        if self.modo not in {"demo", "real"}:
            raise ValueError("API_MODE debe ser demo o real.")
        if self.modo == "real" and (not self.modelo or not self.region_modelo):
            raise ValueError("API_MODE=real exige BEDROCK_MODEL_ID y AWS_REGION.")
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
            modelo=os.environ.get("BEDROCK_MODEL_ID", "").strip(),
            region_modelo=os.environ.get("AWS_REGION", "").strip(),
        )
