"""Preparar, desplegar, observar y retirar exclusivamente el laboratorio S18."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
EVIDENCIAS = ROOT / os.environ.get("EVIDENCE_DIR", "evidencias")
REGION = "eu-north-1"
CUENTA = "398915901237"
NOMBRE = "s18-api"
GRUPO_LOGS = "/s18/clasificador"
MANIFIESTO = ROOT / "evidencias/05-infraestructura.json"


def guardar(nombre: str, datos: dict) -> None:
    destino = EVIDENCIAS / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        json.dumps(datos, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )


def sesion():
    if not os.environ.get("AWS_ACCESS_KEY_ID") and (ROOT / "tmp/aws-config").exists():
        os.environ.setdefault("AWS_CONFIG_FILE", str(ROOT / "tmp/aws-config"))
        os.environ.setdefault("AWS_LOGIN_CACHE_DIRECTORY", str(ROOT / "tmp/aws-login-cache"))
        s = boto3.Session(profile_name="s18", region_name=REGION)
    else:
        s = boto3.Session(region_name=REGION)
    identidad = cliente(s, "sts").get_caller_identity()
    if identidad["Account"] != CUENTA:
        raise RuntimeError("La cuenta activa no es la del laboratorio S18.")
    return s


def cliente(s, servicio):
    return s.client(
        servicio, config=Config(connect_timeout=5, read_timeout=35, retries={"max_attempts": 3})
    )


def configuracion():
    if os.environ.get("LAB_CONFIG"):
        return json.loads(os.environ["LAB_CONFIG"])
    return json.loads(MANIFIESTO.read_text(encoding="utf-8"))


def esperar_consistencia(funcion, codigos, intentos=12):
    for intento in range(intentos):
        try:
            return funcion()
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in codigos or intento == intentos - 1:
                raise
            time.sleep(5)


def crear_rol(iam, nombre, confianza, politica):
    try:
        rol = iam.create_role(
            RoleName=nombre,
            AssumeRolePolicyDocument=json.dumps(confianza),
            Tags=[{"Key": "Proyecto", "Value": "s18"}],
        )["Role"]
    except iam.exceptions.EntityAlreadyExistsException:
        rol = iam.get_role(RoleName=nombre)["Role"]
        etiquetas = {t["Key"]: t["Value"] for t in rol.get("Tags", [])}
        if etiquetas.get("Proyecto") != "s18":
            raise RuntimeError("Existe un rol homónimo que no pertenece a esta práctica.") from None
        iam.update_assume_role_policy(RoleName=nombre, PolicyDocument=json.dumps(confianza))
    iam.put_role_policy(
        RoleName=nombre, PolicyName="s18-permisos", PolicyDocument=json.dumps(politica)
    )
    return rol["Arn"]


def preparar(s, sub):
    if not re.fullmatch(
        r"repo:thePlAtaZ(?:@\d+)?/sesion18-cicd(?:@\d+)?:environment:staging", sub, re.IGNORECASE
    ):
        raise ValueError("El sub debe ser el observado para thePlAtaZ/sesion18-cicd y staging.")
    if MANIFIESTO.exists():
        cfg = json.loads(MANIFIESTO.read_text(encoding="utf-8"))
        if (
            cfg.get("cuenta") == CUENTA
            and cfg.get("nombre") == NOMBRE
            and cfg.get("oidc_sub") == sub
            and cfg.get("cluster_arn")
            and not cfg.get("estado")
        ):
            completar_preparacion(s, cfg)
            return
        raise RuntimeError(
            "Ya hay un manifiesto de infraestructura: revisa su estado antes de preparar otra vez."
        )
    ec2, ecs, ecr, iam, logs, cw = [
        cliente(s, x) for x in ("ec2", "ecs", "ecr", "iam", "logs", "cloudwatch")
    ]
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}])["Vpcs"]
    if len(vpcs) != 1:
        raise RuntimeError("Se necesita una VPC por defecto; no se modifican otras redes.")
    subredes = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpcs[0]["VpcId"]]}])[
        "Subnets"
    ]
    config = {
        "cuenta": CUENTA,
        "region": REGION,
        "nombre": NOMBRE,
        "cluster": NOMBRE,
        "servicio": NOMBRE,
        "familia": NOMBRE,
        "grupo_logs": GRUPO_LOGS,
        "creado_utc": datetime.now(UTC).isoformat(),
        "oidc_sub": sub,
        "subredes": [x["SubnetId"] for x in subredes if x.get("DefaultForAz")][:2],
    }
    if not config["subredes"]:
        raise RuntimeError("No se encontraron subredes públicas por defecto.")
    guardar(MANIFIESTO.name, config)
    repo = ecr.create_repository(
        repositoryName=NOMBRE,
        imageTagMutability="IMMUTABLE",
        imageScanningConfiguration={"scanOnPush": True},
        tags=[{"Key": "Proyecto", "Value": "s18"}],
    )["repository"]
    config.update(repositorio=repo["repositoryUri"], repositorio_arn=repo["repositoryArn"])
    guardar(MANIFIESTO.name, config)
    sg = ec2.create_security_group(
        GroupName=NOMBRE,
        Description="Laboratorio S18: acceso HTTP solo desde el ejecutor",
        VpcId=vpcs[0]["VpcId"],
        TagSpecifications=[
            {"ResourceType": "security-group", "Tags": [{"Key": "Proyecto", "Value": "s18"}]}
        ],
    )["GroupId"]
    config["security_group"] = sg
    guardar(MANIFIESTO.name, config)
    logs.create_log_group(logGroupName=GRUPO_LOGS, tags={"Proyecto": "s18"})
    logs.put_retention_policy(logGroupName=GRUPO_LOGS, retentionInDays=3)
    for nombre, patron, valor, unidad in [
        ("Errores5xx", '{ $.evento = "peticion" && $.estado >= 500 }', "1", "Count"),
        ("Peticiones", '{ $.evento = "peticion" }', "1", "Count"),
        ("DuracionMs", '{ $.evento = "peticion" }', "$.duracion_ms", "Milliseconds"),
    ]:
        logs.put_metric_filter(
            logGroupName=GRUPO_LOGS,
            filterName=nombre,
            filterPattern=patron,
            metricTransformations=[
                {
                    "metricName": nombre,
                    "metricNamespace": "S18/API",
                    "metricValue": valor,
                    "unit": unidad,
                }
            ],
        )
    widgets = []
    for i, metrica in enumerate(("Peticiones", "Errores5xx", "DuracionMs")):
        widgets.append(
            {
                "type": "metric",
                "x": i * 8,
                "y": 0,
                "width": 8,
                "height": 6,
                "properties": {
                    "title": metrica,
                    "region": REGION,
                    "metrics": [["S18/API", metrica]],
                    "stat": "p95" if metrica == "DuracionMs" else "Sum",
                    "period": 60,
                },
            }
        )
    cw.put_dashboard(DashboardName=NOMBRE, DashboardBody=json.dumps({"widgets": widgets}))
    cw.put_metric_alarm(
        AlarmName="s18-errores-5xx",
        Namespace="S18/API",
        MetricName="Errores5xx",
        Statistic="Sum",
        Period=60,
        EvaluationPeriods=1,
        Threshold=1,
        ComparisonOperator="GreaterThanOrEqualToThreshold",
        TreatMissingData="notBreaching",
        ActionsEnabled=False,
    )
    proveedores = iam.list_open_id_connect_providers()["OpenIDConnectProviderList"]
    provider = f"arn:aws:iam::{CUENTA}:oidc-provider/token.actions.githubusercontent.com"
    config["oidc_creado"] = provider not in [x["Arn"] for x in proveedores]
    if config["oidc_creado"]:
        iam.create_open_id_connect_provider(
            Url="https://token.actions.githubusercontent.com",
            ClientIDList=["sts.amazonaws.com"],
            Tags=[{"Key": "Proyecto", "Value": "s18"}],
        )
    config["oidc_provider"] = provider
    guardar(MANIFIESTO.name, config)
    confianza_ecs = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "ecs-tasks.amazonaws.com"},
                "Action": "sts:AssumeRole",
                "Condition": {
                    "StringEquals": {"aws:SourceAccount": CUENTA},
                    "ArnLike": {"aws:SourceArn": f"arn:aws:ecs:{REGION}:{CUENTA}:*"},
                },
            }
        ],
    }
    ejecucion = {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
            {
                "Effect": "Allow",
                "Action": [
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:BatchGetImage",
                ],
                "Resource": repo["repositoryArn"],
            },
            {
                "Effect": "Allow",
                "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": f"arn:aws:logs:{REGION}:{CUENTA}:log-group:{GRUPO_LOGS}:*",
            },
        ],
    }
    config["rol_ejecucion"] = crear_rol(iam, "s18-ejecucion", confianza_ecs, ejecucion)
    cluster = ecs.create_cluster(clusterName=NOMBRE, tags=[{"key": "Proyecto", "value": "s18"}])[
        "cluster"
    ]
    config["cluster_arn"] = cluster["clusterArn"]
    guardar(MANIFIESTO.name, config)
    completar_preparacion(s, config)


def completar_preparacion(s, config):
    ecs, iam = cliente(s, "ecs"), cliente(s, "iam")
    sg, sub = config["security_group"], config["oidc_sub"]
    provider = config["oidc_provider"]
    repo = {"repositoryArn": config["repositorio_arn"]}
    # En una cuenta que estrena ECS puede faltar la propagación del rol vinculado.
    try:
        iam.get_role(RoleName="AWSServiceRoleForECS")
    except iam.exceptions.NoSuchEntityException:
        iam.create_service_linked_role(AWSServiceName="ecs.amazonaws.com")
    td = esperar_consistencia(
        lambda: registrar_tarea(ecs, config, config["repositorio"] + ":bootstrap", False),
        {"InvalidParameterException"},
    )
    esperar_consistencia(
        lambda: ecs.create_service(
            cluster=NOMBRE,
            serviceName=NOMBRE,
            taskDefinition=td,
            desiredCount=0,
            launchType="FARGATE",
            networkConfiguration={
                "awsvpcConfiguration": {
                    "subnets": config["subredes"],
                    "securityGroups": [sg],
                    "assignPublicIp": "ENABLED",
                }
            },
            deploymentConfiguration={
                "minimumHealthyPercent": 100,
                "maximumPercent": 200,
                "deploymentCircuitBreaker": {"enable": True, "rollback": True},
            },
            tags=[{"key": "Proyecto", "value": "s18"}],
        ),
        {"InvalidParameterException"},
    )
    servicio_arn = f"arn:aws:ecs:{REGION}:{CUENTA}:service/{NOMBRE}/{NOMBRE}"
    confianza_gh = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Federated": provider},
                "Action": "sts:AssumeRoleWithWebIdentity",
                "Condition": {
                    "StringEquals": {
                        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                        "token.actions.githubusercontent.com:sub": sub,
                    }
                },
            }
        ],
    }
    permisos = {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
            {
                "Effect": "Allow",
                "Action": [
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:BatchGetImage",
                    "ecr:InitiateLayerUpload",
                    "ecr:UploadLayerPart",
                    "ecr:CompleteLayerUpload",
                    "ecr:PutImage",
                    "ecr:DescribeImages",
                ],
                "Resource": repo["repositoryArn"],
            },
            {
                "Effect": "Allow",
                "Action": [
                    "ecs:RegisterTaskDefinition",
                    "ecs:DescribeTaskDefinition",
                    "ecs:ListTasks",
                ],
                "Resource": "*",
            },
            {
                "Effect": "Allow",
                "Action": ["ecs:UpdateService", "ecs:DescribeServices"],
                "Resource": servicio_arn,
            },
            {
                "Effect": "Allow",
                "Action": "ecs:DescribeTasks",
                "Resource": f"arn:aws:ecs:{REGION}:{CUENTA}:task/{NOMBRE}/*",
            },
            {
                "Effect": "Allow",
                "Action": "ecs:TagResource",
                "Resource": f"arn:aws:ecs:{REGION}:{CUENTA}:task-definition/{NOMBRE}:*",
            },
            {
                "Effect": "Allow",
                "Action": ["ec2:DescribeNetworkInterfaces", "ec2:DescribeSecurityGroups"],
                "Resource": "*",
            },
            {
                "Effect": "Allow",
                "Action": ["ec2:AuthorizeSecurityGroupIngress", "ec2:RevokeSecurityGroupIngress"],
                "Resource": f"arn:aws:ec2:{REGION}:{CUENTA}:security-group/{sg}",
            },
            {
                "Effect": "Allow",
                "Action": ["logs:FilterLogEvents", "logs:DescribeLogStreams", "logs:GetLogEvents"],
                "Resource": f"arn:aws:logs:{REGION}:{CUENTA}:log-group:{GRUPO_LOGS}:*",
            },
            {
                "Effect": "Allow",
                "Action": "iam:PassRole",
                "Resource": config["rol_ejecucion"],
                "Condition": {"StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}},
            },
        ],
    }
    config["rol_github"] = crear_rol(iam, "s18-github", confianza_gh, permisos)
    config["estado"] = "preparado"
    guardar(MANIFIESTO.name, config)
    guardar("05-confianza-oidc.json", confianza_gh)
    guardar("05-permisos-github.json", permisos)
    print(
        json.dumps(
            {
                "rol_github": config["rol_github"],
                "repositorio": config["repositorio"],
                "estado": "preparado",
            }
        )
    )


def registrar_tarea(ecs, cfg, imagen, fallo):
    tarea = ecs.register_task_definition(
        family=NOMBRE,
        executionRoleArn=cfg["rol_ejecucion"],
        networkMode="awsvpc",
        requiresCompatibilities=["FARGATE"],
        cpu="256",
        memory="512",
        runtimePlatform={"cpuArchitecture": "X86_64", "operatingSystemFamily": "LINUX"},
        tags=[{"key": "Proyecto", "value": "s18"}],
        containerDefinitions=[
            {
                "name": "api",
                "image": imagen,
                "essential": True,
                "portMappings": [{"containerPort": 8000, "protocol": "tcp"}],
                "environment": [
                    {"name": "APP_ENV", "value": "staging"},
                    {"name": "API_MODE", "value": "demo"},
                    {"name": "SIMULAR_FALLO_PROVEEDOR", "value": "true" if fallo else "false"},
                ],
                "healthCheck": {
                    "command": [
                        "CMD-SHELL",
                        'python -c "import urllib.request; '
                        "urllib.request.urlopen("
                        "'http://127.0.0.1:8000/health', timeout=2).close()\"",
                    ],
                    "interval": 15,
                    "timeout": 3,
                    "retries": 3,
                    "startPeriod": 20,
                },
                "logConfiguration": {
                    "logDriver": "awslogs",
                    "options": {
                        "awslogs-group": GRUPO_LOGS,
                        "awslogs-region": REGION,
                        "awslogs-stream-prefix": "ecs",
                    },
                },
            }
        ],
    )["taskDefinition"]
    return tarea["taskDefinitionArn"]


def abrir_acceso(s, cfg):
    with urlopen("https://checkip.amazonaws.com", timeout=10) as r:
        ip = r.read().decode().strip()
    if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", ip):
        raise RuntimeError("No se pudo determinar la IP del ejecutor.")
    ec2 = cliente(s, "ec2")
    grupo = ec2.describe_security_groups(GroupIds=[cfg["security_group"]])["SecurityGroups"][0]
    if grupo["IpPermissions"]:
        ec2.revoke_security_group_ingress(
            GroupId=cfg["security_group"], IpPermissions=grupo["IpPermissions"]
        )
    ec2.authorize_security_group_ingress(
        GroupId=cfg["security_group"],
        IpPermissions=[
            {
                "IpProtocol": "tcp",
                "FromPort": 8000,
                "ToPort": 8000,
                "IpRanges": [{"CidrIp": ip + "/32", "Description": "Ejecutor de la practica S18"}],
            }
        ],
    )


def obtener_tarea(s, cfg):
    ecs = cliente(s, "ecs")
    servicio = ecs.describe_services(cluster=NOMBRE, services=[NOMBRE])["services"][0]
    arns = ecs.list_tasks(cluster=NOMBRE, serviceName=NOMBRE, desiredStatus="RUNNING")["taskArns"]
    tareas = ecs.describe_tasks(cluster=NOMBRE, tasks=arns)["tasks"] if arns else []
    actuales = [t for t in tareas if t["taskDefinitionArn"] == servicio["taskDefinition"]]
    if len(actuales) != 1:
        raise RuntimeError("Se esperaba una tarea estable de la revisión activa.")
    tarea = actuales[0]
    eni = next(
        d["value"]
        for a in tarea["attachments"]
        for d in a.get("details", [])
        if d["name"] == "networkInterfaceId"
    )
    interfaz = cliente(s, "ec2").describe_network_interfaces(NetworkInterfaceIds=[eni])[
        "NetworkInterfaces"
    ][0]
    return tarea, "http://" + interfaz["Association"]["PublicIp"] + ":8000"


def desplegar(s, cfg, commit, fallo=False):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("La versión debe ser un SHA completo de commit.")
    ecr, ecs = cliente(s, "ecr"), cliente(s, "ecs")
    imagen = ecr.describe_images(repositoryName=NOMBRE, imageIds=[{"imageTag": "sha-" + commit}])[
        "imageDetails"
    ][0]
    digest = imagen["imageDigest"]
    if os.environ.get("EXPECTED_DIGEST") and os.environ["EXPECTED_DIGEST"] != digest:
        raise RuntimeError("El digest de ECR no coincide con el manifiesto validado de la release.")
    ref = cfg["repositorio"] + "@" + digest
    abrir_acceso(s, cfg)
    previa = ecs.describe_services(cluster=NOMBRE, services=[NOMBRE])["services"][0][
        "taskDefinition"
    ]
    td = registrar_tarea(ecs, cfg, ref, fallo)
    ecs.update_service(cluster=NOMBRE, service=NOMBRE, taskDefinition=td, desiredCount=1)
    ecs.get_waiter("services_stable").wait(
        cluster=NOMBRE, services=[NOMBRE], WaiterConfig={"Delay": 10, "MaxAttempts": 50}
    )
    tarea, url = obtener_tarea(s, cfg)
    if tarea["taskDefinitionArn"] != td or tarea["containers"][0].get("imageDigest") != digest:
        raise RuntimeError(
            "El servicio quedó estable con otra revisión o digest; despliegue fallido."
        )
    informe = {
        "fecha_utc": datetime.now(UTC).isoformat(),
        "commit": commit,
        "digest": digest,
        "operacion": os.environ.get("ACCION", "fallo" if fallo else "desplegar"),
        "imagen": ref,
        "task_definition": td,
        "revision_anterior": previa,
        "url_temporal": url,
        "fallo_inyectado": fallo,
        "tarea": tarea["taskArn"],
        "digest_ejecutado": tarea["containers"][0]["imageDigest"],
    }
    guardar("06-ultimo-despliegue.json", informe)
    if not fallo:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/smoke.py"),
                "--url",
                url,
                "--version",
                commit,
                "--salida",
                str(EVIDENCIAS / "06-smoke-staging.json"),
            ],
            check=True,
        )
    else:
        req = Request(
            url + "/clasificar",
            data=b'{"texto":"Mi cuenta ficticia falla."}',
            headers={"Content-Type": "application/json"},
        )
        try:
            urlopen(req, timeout=10)
        except HTTPError as exc:
            if exc.code != 502:
                raise
            informe["respuesta_fallo"] = json.loads(exc.read())
            guardar("07-fallo-staging.json", informe)
        else:
            raise RuntimeError("El fallo inyectado no devolvió el 502 esperado.")
    print(json.dumps(informe))


def buscar_logs(logs, request_id, inicio_ms):
    patron = '{ $.request_id = "' + request_id + '" }'
    paginas = logs.get_paginator("filter_log_events").paginate(
        logGroupName=GRUPO_LOGS,
        filterPattern=patron,
        startTime=inicio_ms,
        PaginationConfig={"MaxItems": 1},
    )
    return [evento for pagina in paginas for evento in pagina.get("events", [])]


def observar(s, cfg):
    abrir_acceso(s, cfg)
    tarea, url = obtener_tarea(s, cfg)
    req = Request(
        url + "/clasificar",
        data=b'{"texto":"Mi cuenta ficticia falla."}',
        headers={"Content-Type": "application/json"},
    )
    try:
        respuesta = urlopen(req, timeout=10)
    except HTTPError as exc:
        respuesta = exc
    with respuesta:
        cuerpo = json.loads(respuesta.read())
        estado = respuesta.status
    rid = cuerpo["request_id"]
    eventos = []
    inicio_busqueda = int((time.time() - 300) * 1000)
    logs = cliente(s, "logs")
    for _ in range(12):
        eventos = buscar_logs(logs, rid, inicio_busqueda)
        if eventos:
            break
        time.sleep(5)
    informe = {
        "fecha_utc": datetime.now(UTC).isoformat(),
        "estado_http": estado,
        "respuesta": cuerpo,
        "version": cuerpo["version"],
        "request_id": rid,
        "digest": tarea["containers"][0].get("imageDigest"),
        "logs_cloudwatch": [
            {k: e[k] for k in ("timestamp", "message", "logStreamName")} for e in eventos
        ],
    }
    guardar("07-observacion.json", informe)
    print(json.dumps(informe))
    if estado >= 500:
        raise SystemExit(1)
    if estado != 200 or not eventos:
        raise RuntimeError("No se pudo acreditar la respuesta y su registro en CloudWatch.")


def limpiar(s, cfg):
    if cfg.get("nombre") != NOMBRE or cfg.get("cuenta") != CUENTA:
        raise RuntimeError("El manifiesto no corresponde a esta práctica.")
    ecs, iam, ec2, logs, cw, ecr = [
        cliente(s, x) for x in ("ecs", "iam", "ec2", "logs", "cloudwatch", "ecr")
    ]
    ecs.update_service(cluster=NOMBRE, service=NOMBRE, desiredCount=0)
    ecs.get_waiter("services_stable").wait(
        cluster=NOMBRE, services=[NOMBRE], WaiterConfig={"Delay": 10, "MaxAttempts": 30}
    )
    ecs.delete_service(cluster=NOMBRE, service=NOMBRE)
    ecs.get_waiter("services_inactive").wait(
        cluster=NOMBRE, services=[NOMBRE], WaiterConfig={"Delay": 5, "MaxAttempts": 30}
    )
    for estado in ("ACTIVE", "INACTIVE"):
        arns = ecs.list_task_definitions(familyPrefix=NOMBRE, status=estado)["taskDefinitionArns"]
        for arn in arns:
            if arn.split("/")[-1].split(":")[0] == NOMBRE and estado == "ACTIVE":
                ecs.deregister_task_definition(taskDefinition=arn)
    ecs.delete_cluster(cluster=NOMBRE)
    esperar_consistencia(
        lambda: ec2.delete_security_group(GroupId=cfg["security_group"]),
        {"DependencyViolation"},
        intentos=30,
    )
    ecr.delete_repository(repositoryName=NOMBRE, force=True)
    cw.delete_alarms(AlarmNames=["s18-errores-5xx"])
    cw.delete_dashboards(DashboardNames=[NOMBRE])
    logs.delete_log_group(logGroupName=GRUPO_LOGS)
    for rol in ("s18-github", "s18-ejecucion"):
        iam.delete_role_policy(RoleName=rol, PolicyName="s18-permisos")
        iam.delete_role(RoleName=rol)
    if cfg.get("oidc_creado"):
        iam.delete_open_id_connect_provider(OpenIDConnectProviderArn=cfg["oidc_provider"])
    cfg["estado"] = "retirado"
    cfg["retirado_utc"] = datetime.now(UTC).isoformat()
    guardar(MANIFIESTO.name, cfg)
    guardar(
        "09-limpieza.json",
        {
            "fecha_utc": cfg["retirado_utc"],
            "cluster": NOMBRE,
            "tareas_activas": ecs.list_tasks(cluster=cfg["cluster_arn"])["taskArns"]
            if ecs.describe_clusters(clusters=[NOMBRE])["clusters"]
            and ecs.describe_clusters(clusters=[NOMBRE])["clusters"][0]["status"] == "ACTIVE"
            else [],
            "recursos_retirados": [
                "servicio ECS",
                "cluster ECS",
                "grupo de seguridad propio",
                "ECR e imágenes",
                "logs",
                "dashboard",
                "alarma",
                "roles dedicados",
                "OIDC propio",
            ],
            "vpc_por_defecto_conservada": True,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accion", choices=["preparar", "desplegar", "fallo", "observar", "limpiar"])
    parser.add_argument("--sub")
    parser.add_argument("--commit")
    args = parser.parse_args()
    s = sesion()
    if args.accion == "preparar":
        preparar(s, args.sub or "")
    else:
        cfg = configuracion()
        if cfg.get("estado") == "retirado":
            raise RuntimeError("El laboratorio ya está retirado.")
        if args.accion in {"desplegar", "fallo"}:
            desplegar(s, cfg, args.commit or "", args.accion == "fallo")
        elif args.accion == "observar":
            observar(s, cfg)
        elif args.accion == "limpiar":
            limpiar(s, cfg)


if __name__ == "__main__":
    main()
