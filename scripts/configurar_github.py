"""Configurar únicamente el repositorio y las reglas de la práctica S18."""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "thePlAtaZ/sesion18-cicd"
GH = shutil.which("gh") or str(ROOT / "tmp/gh/gh.exe")
if (ROOT / "tmp/gh-config").is_dir():
    os.environ.setdefault("GH_CONFIG_DIR", str(ROOT / "tmp/gh-config"))


def gh(*args, datos=None):
    argumentos = [GH, *args]
    if datos is not None:
        argumentos += ["--input", "-"]
    proceso = subprocess.run(
        argumentos,
        input=None if datos is None else json.dumps(datos),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
    )
    if proceso.returncode:
        raise RuntimeError(proceso.stderr.strip())
    return proceso.stdout


def api(ruta, metodo="GET", datos=None):
    texto = gh("api", ruta, "--method", metodo, datos=datos)
    return json.loads(texto) if texto.strip() else None


def guardar(nombre, datos):
    (ROOT / "evidencias" / nombre).write_text(
        json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def variable(nombre, valor):
    gh("variable", "set", nombre, "--repo", REPO, "--body", valor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accion", choices=["crear", "proteger", "activar-aws", "retirar-aws"])
    args = parser.parse_args()
    identidad = api("user")
    if identidad["login"].lower() != "theplataz":
        raise RuntimeError("La cuenta autenticada debe ser thePlAtaZ.")
    if args.accion == "crear":
        gh(
            "repo",
            "create",
            REPO,
            "--public",
            "--description",
            "Sesión 18: CI/CD, monitorización y rollback de una API de IA",
        )
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/" + REPO + ".git"],
            cwd=ROOT,
            check=True,
        )
        helper = '!"' + GH.replace("\\", "/") + '" auth git-credential'
        subprocess.run(
            ["git", "config", "--local", "credential.https://github.com.helper", helper],
            cwd=ROOT,
            check=True,
        )
        subprocess.run(["git", "push", "--set-upstream", "origin", "main"], cwd=ROOT, check=True)
        api(
            f"repos/{REPO}/actions/permissions/workflow",
            "PUT",
            {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False},
        )
        api(
            f"repos/{REPO}/environments/staging",
            "PUT",
            {
                "deployment_branch_policy": {
                    "protected_branches": False,
                    "custom_branch_policies": True,
                }
            },
        )
        api(
            f"repos/{REPO}/environments/staging/deployment-branch-policies",
            "POST",
            {"name": "main", "type": "branch"},
        )
        variable("LAB_ENABLED", "false")
        guardar("05-entorno-github.json", api(f"repos/{REPO}/environments/staging"))
    elif args.accion == "proteger":
        reglas = json.loads((ROOT / ".github/rulesets/main.json").read_text())
        resultado = api(f"repos/{REPO}/rulesets", "POST", reglas)
        guardar("05-reglas-main.json", resultado)
    elif args.accion == "activar-aws":
        cfg = json.loads((ROOT / "evidencias/05-infraestructura.json").read_text())
        variable("AWS_ROLE_ARN", cfg["rol_github"])
        variable("ECR_REPOSITORY", cfg["repositorio"])
        variable("LAB_CONFIG", json.dumps(cfg))
        variable("LAB_ENABLED", "true")
    else:
        variable("LAB_ENABLED", "false")
    print("Configuración aplicada:", args.accion, REPO)


if __name__ == "__main__":
    main()
