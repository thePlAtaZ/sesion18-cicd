"""Regresión real: una página vacía de CloudWatch no termina la búsqueda."""

import boto3
from botocore.stub import Stubber

from aws.laboratorio import GRUPO_LOGS, buscar_logs


def test_busqueda_continua_tras_pagina_vacia_con_token():
    logs = boto3.client(
        "logs",
        region_name="eu-north-1",
        aws_access_key_id="ficticia",
        aws_secret_access_key="ficticia",
    )
    params = {
        "logGroupName": GRUPO_LOGS,
        "filterPattern": '{ $.request_id = "peticion-ficticia" }',
        "startTime": 1000,
    }
    evento = {
        "logStreamName": "ecs/api/prueba",
        "timestamp": 2000,
        "message": '{"request_id":"peticion-ficticia","estado":502}',
        "ingestionTime": 2001,
        "eventId": "evento-ficticio",
    }
    with Stubber(logs) as stub:
        stub.add_response("filter_log_events", {"events": [], "nextToken": "segunda"}, params)
        stub.add_response(
            "filter_log_events", {"events": [evento]}, dict(params, nextToken="segunda")
        )
        assert buscar_logs(logs, "peticion-ficticia", 1000) == [evento]
        stub.assert_no_pending_responses()


def test_busqueda_sin_registros_devuelve_lista_vacia():
    logs = boto3.client(
        "logs",
        region_name="eu-north-1",
        aws_access_key_id="ficticia",
        aws_secret_access_key="ficticia",
    )
    with Stubber(logs) as stub:
        stub.add_response("filter_log_events", {"events": []})
        assert buscar_logs(logs, "peticion-ficticia", 1000) == []
        stub.assert_no_pending_responses()
