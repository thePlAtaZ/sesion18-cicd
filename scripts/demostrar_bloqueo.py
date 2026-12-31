"""Demuestra un fallo de comportamiento en una copia aislada de la API."""

import difflib
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    temporal = ROOT / "tmp"
    temporal.mkdir(exist_ok=True)
    copia = Path(tempfile.mkdtemp(prefix="ci-fallo-", dir=temporal)).resolve()
    if not copia.is_relative_to(temporal.resolve()):
        raise RuntimeError("La copia debe quedar dentro de tmp/.")
    originales = [
        ROOT / nombre
        for nombre in (
            "app.py",
            "config.py",
            "modelos.py",
            "proveedor.py",
            "pyproject.toml",
            "aws/laboratorio.py",
        )
    ]
    originales.extend(sorted((ROOT / "tests").glob("*.py")))
    huellas = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in originales
    }
    for archivo in originales:
        destino = copia / archivo.relative_to(ROOT)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(archivo, destino)

    original = (copia / "app.py").read_text(encoding="utf-8")
    correcto = """        except ErrorProveedor:
            return error(request, 502, "fallo_proveedor", "No se pudo consultar al proveedor.")"""
    defectuoso = """        except ErrorProveedor:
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
            )"""
    if original.count(correcto) != 1:
        raise RuntimeError("El código cambió: revisa el parche antes de repetir la demostración.")
    (copia / "app.py").write_text(original.replace(correcto, defectuoso), encoding="utf-8")

    # El error debe ser de comportamiento, no de sintaxis o formato.
    subprocess.run([sys.executable, "-m", "ruff", "format", "app.py"], cwd=copia, check=True)
    resultados = []
    comandos = [
        ("analisis", ["-m", "ruff", "check", "."]),
        ("formato", ["-m", "ruff", "format", "--check", "."]),
        ("tests", ["-m", "pytest", "-q", "--tb=short", "--junitxml=tests-defecto.xml"]),
    ]
    for nombre, argumentos in comandos:
        proceso = subprocess.run(
            [sys.executable, *argumentos],
            cwd=copia,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        resultados.append(
            {
                "comprobacion": nombre,
                "comando": "python " + " ".join(argumentos),
                "codigo_salida": proceso.returncode,
                "salida": proceso.stdout + proceso.stderr,
            }
        )

    suites = list(ET.parse(copia / "tests-defecto.xml").getroot().iter("testsuite"))
    fallos = sum(int(s.get("failures", 0)) for s in suites)
    total = sum(int(s.get("tests", 0)) for s in suites)
    sin_cambios = all(
        hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == h for p, h in huellas.items()
    )
    comprobado = (
        resultados[0]["codigo_salida"] == 0
        and resultados[1]["codigo_salida"] == 0
        and resultados[2]["codigo_salida"] == 1
        and fallos > 0
        and sin_cambios
    )
    informe = {
        "fecha_utc": datetime.now(UTC).isoformat(),
        "alcance": "Prueba local en copia aislada; no acredita bloqueo en GitHub.",
        "fallo_introducido": "Inventar una clasificación cuando falla el proveedor.",
        "tests_ejecutados": total,
        "tests_fallidos": fallos,
        "originales_sin_cambios": sin_cambios,
        "fallo_detectado_como_se_esperaba": comprobado,
        "comprobaciones": resultados,
    }
    out = ROOT / "evidencias"
    out.mkdir(exist_ok=True)
    (out / "04-fallo-controlado-local.json").write_text(
        json.dumps(informe, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    shutil.copyfile(copia / "tests-defecto.xml", out / "04-tests-defecto.xml")
    (out / "04-tests-defecto.txt").write_text(resultados[2]["salida"], encoding="utf-8")
    parche = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            (copia / "app.py").read_text(encoding="utf-8").splitlines(keepends=True),
            fromfile="a/app.py",
            tofile="b/app.py",
        )
    )
    cambios = ROOT / "cambios"
    cambios.mkdir(exist_ok=True)
    (cambios / "01-ocultar-fallo-proveedor.patch").write_text(
        parche, encoding="utf-8", newline="\n"
    )
    if not comprobado:
        raise SystemExit("La demostración no produjo el fallo esperado. Revisa las evidencias.")
    print(f"Fallo detectado: {fallos} de {total} tests fallaron; análisis y formato correctos.")
    print("Los archivos originales permanecen intactos. Evidencias guardadas en evidencias/04-*.")


if __name__ == "__main__":
    main()
