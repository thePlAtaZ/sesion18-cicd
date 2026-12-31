# Sesión 18 - CI/CD y monitorización

**Alumno:** Ernesto de la Plata. **Fecha del ensayo:** 31/12/2026.

Repositorio: [thePlAtaZ/sesion18-cicd](https://github.com/thePlAtaZ/sesion18-cicd).

He automatizado las pruebas, la construcción y la publicación de una API de
clasificación de incidencias, y he desplegado dos versiones en un entorno de
pruebas de AWS. He comprobado que una PR defectuosa queda bloqueada, he detectado
un fallo controlado en staging y he recuperado el digest anterior. Después he
exportado las evidencias y retirado los recursos del laboratorio.

## 1. Objetivo y alcance

El servicio recibe una incidencia ficticia y devuelve categoría, prioridad y
orientación en JSON. La práctica se centra en las garantías de entrega y
recuperación: qué versión se prueba, qué artefacto se publica y cuál responde.

Para CI y staging he utilizado el proveedor de demo, determinista y sin llamadas
de pago. El adaptador opcional Bedrock está implementado y probado con respuestas
del SDK simuladas. No he presentado estas pruebas como inferencias reales ni
como una evaluación de la calidad de un modelo.

```text
PR -> Calidad + Tests + Imagen/smoke -> CI obligatoria -> main
main -> mismas comprobaciones -> imagen validada -> ECR -> release
main + workflow_dispatch -> ECS/Fargate por digest -> smoke HTTP
vigilancia -> CloudWatch -> fallo detectado -> rollback al digest A
```

La implementación está en `app.py`, `modelos.py`, `proveedor.py` y `config.py`.
Los workflows están en `.github/workflows/` y la operación del laboratorio en
`aws/laboratorio.py`. El README contiene los comandos de reproducción y limpieza.

## 2. Contrato y pruebas de la API

`GET /health` informa del estado del proceso, versión, entorno y modo. No consulta
al proveedor. `POST /clasificar` recibe un único campo `texto`, cadena de 1 a
1000 caracteres después de eliminar espacios exteriores.

La API valida también la salida: categorías `acceso`, `facturacion`, `tecnica`
u `otra`; prioridades `alta`, `media` o `baja`; y una respuesta no vacía. Una
entrada inválida devuelve 422 sin consultar al proveedor. Los fallos del proveedor
producen 502, el timeout simulado 504 y los errores inesperados 500. Los errores
incluyen un identificador de petición y no contienen una clasificación inventada.

Las versiones A y B han superado **47 casos de prueba**, con
**0 fallos**. La suite final contiene **49 casos**, tras añadir
dos regresiones para la lectura paginada de CloudWatch. Se cubren entrada válida e inválida, límites, fallo y timeout del
proveedor, salida incorrecta, logs, configuración y adaptador Bedrock simulado.
Las peticiones de TestClient recorren la API en memoria; los smokes de la imagen
y de Fargate se realizan por HTTP contra procesos realmente arrancados.

Evidencias: informe JUnit de la publicación B en
`evidencias/ejecuciones/52941769916/tests/tests.xml` y verificación
local en `evidencias/10-verificacion-final.json`.

## 3. Bloqueo de un cambio defectuoso

He abierto la [PR #1](https://github.com/thePlAtaZ/sesion18-cicd/pull/1) con un
cambio deliberadamente incorrecto: al fallar el proveedor, la API devuelve 200
con una clasificación inventada. El código construye y arranca, pero incumple
el contrato de errores.

| Comprobación en GitHub | Resultado observado |
|---|---|
| Calidad | Correcta |
| Imagen Docker y smoke | Correctos |
| Tests | 7 fallos de 47 casos |
| CI obligatoria | Fallida |
| Estado de integración de la PR | BLOCKED |

La regla activa de `main` exige PR y el check `CI obligatoria`, prueba con la
base actualizada y bloquea borrado y force push. No concede bypass. En este
repositorio individual he fijado cero aprobaciones de otra persona, manteniendo
obligatorios los checks. La PR defectuosa queda sin integrar.

He conservado el ruleset leído de GitHub, los resultados y el estado de bloqueo
en `05-reglas-main.json`, `04-ci-defecto.json` y `04-pr-bloqueada.json`.
La ejecución defectuosa es [CI de la PR #1](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52940779968).

## 4. Construir una vez y desplegar el mismo artefacto

Al integrar en `main`, `publicar.yml` repite las comprobaciones sobre ese commit.
El job de imagen construye Docker, arranca el contenedor y comprueba salud,
versión y clasificación. Conserva la imagen probada como archivo y el job de
publicación la carga y la sube a ECR, sin reconstruirla.

ECR utiliza tags inmutables `sha-<commit>`. Cada release conserva `entrega.json`
con commit, digest y ejecución de publicación. Staging exige una release y una
publicación correcta, contrasta su digest con ECR y registra la tarea con
`repositorio@sha256:...`. Comprueba después el digest ejecutado y la versión HTTP.

| Versión | Commit | Publicación | Despliegue |
|---|---|---|---|
| A | `b1150578e1` | [Correcta](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52941309630) | [Correcto](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52941622754) |
| B | `30d7c1083b` | [Correcta](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52941769916) | [Correcto](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52942059991) |

Digests completos conservados y contrastados con ECS:

```text
A: sha256:c3a8961f2b06c5619be6cc7dc993c7e363f64cfc24f8f163158781aa61acc2d6
B: sha256:eb80832aab7f22a91b6af659cc7c300264797aeff5ee32fbc121759c3af9e346
```

Las acciones externas están fijadas a commits completos de 40 caracteres y la
base de Python a su digest. Las dependencias directas y transitivas están fijadas
por versión; ese bloqueo todavía no incluye hashes de las descargas de Python.
La referencia oficial verificada de cada acción queda en `03-referencias-ci.json`.

## 5. Identidad, permisos y configuración

He utilizado la cuenta de laboratorio `398915901237`, región `eu-north-1`.
La preparación utiliza la sesión temporal del alumno y crea roles dedicados.
Los workflows autorizados obtienen credenciales temporales mediante OIDC.

Las PR solo reciben `contents: read`. Los jobs que operan AWS declaran
`environment: staging`, restringido a la rama `main`, y permiso para solicitar
el token OIDC. He observado el subject real antes de configurar su confianza:

```text
aud = sts.amazonaws.com
sub = repo:thePlAtaZ@313003521/sesion18-cicd@1519276672:environment:staging
```

La confianza usa ese valor exacto con los IDs inmutables de cuenta y repositorio.
El rol de GitHub publica en el ECR propio y opera el servicio, grupo de seguridad
y logs de S18. `iam:PassRole` se limita al rol de ejecución de esta tarea y al
servicio ECS. Las políticas y el environment leídos se conservan en `evidencias/05-*`.

Modelos y región se configuran mediante `BEDROCK_MODEL_ID` y `AWS_REGION` al
activar el adaptador real. En el ensayo he usado `API_MODE=demo`. No hay claves
en el repositorio ni en la imagen. Los logs no incluyen texto del usuario,
cabeceras de autorización ni mensajes privados de excepciones.

## 6. Staging y comprobaciones HTTP

La tarea Fargate utiliza 0,25 vCPU, 512 MiB y un usuario sin privilegios. El
servicio configura mínimo sano 100 %, máximo 200 % y circuit breaker con
rollback. El check de despliegue exige la revisión y el digest solicitados:
un servicio estable con otra versión no se acepta como despliegue correcto.

El laboratorio utiliza IP pública temporal y un grupo de seguridad que permite
el puerto 8000 solo desde la IP /32 del ejecutor. No he instalado un balanceador;
la URL cambia al sustituir la tarea. Este ensayo no acredita un despliegue sin
cortes ni una URL de producción.

| Ensayo | Versión HTTP | Salud, válida, vacía | HTTP válida, ms |
|---|---|---|---|
| A | `b1150578e1` | 200, 200, 422 | 297.16 |
| B | `30d7c1083b` | 200, 200, 422 | 268.97 |
| Rollback A | `b1150578e1` | 200, 200, 422 | 209.25 |

Los tiempos son medidas individuales desde el runner, con red y conexiones
incluidas. La muestra es pequeña y utiliza reglas de demo: no representa una
latencia de inferencia ni un percentil de producción.

## 7. Detección del fallo y correlación con CloudWatch

Después de desplegar B correctamente, he activado
`SIMULAR_FALLO_PROVEEDOR=true` mediante la acción `fallo`, permitida solo en
staging. Se conserva la imagen B; cambia la configuración de su tarea.
`/health` continúa disponible, pero `/clasificar` devuelve 502.

La vigilancia ha enviado una petición funcional y ha terminado en rojo:
[fallo detectado en staging](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52943862934).
El identificador devuelto al cliente permite localizar el mismo evento en
CloudWatch. Ejemplo real del registro exportado:

```json
{
  "request_id": "6b3b26ee-b5c1-46cf-8fb9-2155550e0b15",
  "version": "30d7c1083b1b046995f8bbf7d0a4db8f1ff5cfd6",
  "estado": 502,
  "duracion_ms": 0.544,
  "codigo_error": "fallo_proveedor"
}
```

En la primera búsqueda encontré una página vacía con token de continuación.
He corregido el lector para recorrer todas las páginas y acotar el intervalo
temporal, y he añadido dos pruebas con Stubber. La corrección superó CI en la
[PR #4](https://github.com/thePlAtaZ/sesion18-cicd/pull/4). Conservo la observación
inicial y su correlación posterior sin alterar los informes descargados de GitHub.

![Panel del ensayo exportado directamente de CloudWatch: errores 5xx y p95 de procesamiento, con los hitos de fallo y rollback.](evidencias/08-panel-cloudwatch.png)

He configurado métricas de peticiones, errores 5xx y duración, un dashboard y
una alarma de errores. Las peticiones y la duración incluyen también sondas de
salud. La alarma no tiene acciones de notificación; el fallo del workflow queda
registrado en GitHub. No he integrado APM ni un sistema de trazas distribuidas.

La exportación contiene 128 eventos, con
100 registros de petición y
3 errores 5xx. El máximo p95 por intervalo
disponible en CloudWatch fue 80.42 ms y precede al fallo confirmado de B.
Estas muestras no permiten atribuir causalidad entre el pico y el error ni medir
el rendimiento de un modelo de IA.

El ensayo simula un fallo asociado a la configuración de B. No demuestra que
revertir una imagen pueda reparar por sí solo una caída real de un proveedor
externo que afecte también a la versión anterior.

## 8. Recuperación del digest anterior

He lanzado la acción `rollback` con el commit A. El workflow recupera su release,
selecciona el digest previamente validado y registra una tarea que restaura la
configuración de funcionamiento. No construye una imagen nueva.

El digest ejecutado tras la recuperación coincide exactamente con A:

```text
sha256:c3a8961f2b06c5619be6cc7dc993c7e363f64cfc24f8f163158781aa61acc2d6
```

La comprobación posterior devuelve 200 para salud y clasificación, y 422 para
la entrada vacía. La vigilancia vuelve a verde y encuentra su petición en
CloudWatch: [recuperación verificada](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52944331363).
La operación de rollback está en [ejecución de rollback](https://github.com/thePlAtaZ/sesion18-cicd/actions/runs/52943961105).

Respuesta real de clasificación después de recuperar A:

```json
{
  "version": "b1150578e184122282250f996cb8f66ce1779b8a",
  "request_id": "fbc97d45-bdb8-4434-abca-16829f6a9819",
  "modo": "demo",
  "resultado": {
    "categoria": "acceso",
    "prioridad": "media",
    "respuesta": "Demo local: revisa la incidencia con el equipo de soporte."
  }
}
```

El rollback modifica lo desplegado; `main` conserva la historia de B. No he
reescrito el historial ni integrado el defecto de la PR #1.

## 9. Datos, reproducción y limpieza

La API es stateless y no necesita una base de datos. Para una versión con datos
aplicaría despliegue progresivo con métricas y criterio de parada, migraciones
expand/contract compatibles con la versión anterior y copias con RPO/RTO
definidos y prueba de restauración en un entorno aislado. Recuperar una imagen
no revierte una migración ni restaura los datos. Este apartado es el plan
solicitado; no lo presento como una migración o restauración ejecutadas.

He descargado los informes y logs, desactivado `LAB_ENABLED` y retirado los
recursos propios de S18. La verificación posterior confirma ausencia de tareas,
servicio y cluster activos, repositorio ECR, grupo de seguridad propio, roles
dedicados, proveedor OIDC propio, logs, dashboard y alarma del laboratorio.
Se conservan la VPC y subredes por defecto y el rol vinculado administrado por
AWS para ECS. Las revisiones de tareas quedan desregistradas, sin ejecución.

Las comprobaciones de limpieza están en `09-limpieza.json` y
`09-verificacion-recursos.json`. Las URLs temporales del ensayo ya no están
activas. El README permite reproducir las pruebas y preparar un laboratorio
nuevo conservando antes las evidencias históricas.

La entrega incluye código, workflows, tests, políticas, evidencias, este informe
y un manifiesto SHA-256. Excluye credenciales, cachés, entornos virtuales,
instaladores y los materiales de clase.

## Referencias de implementación

[Tests con FastAPI](https://fastapi.tiangolo.com/tutorial/testing/),
[rulesets de GitHub](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository),
[OIDC entre GitHub y AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
y [circuit breaker de ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/deployment-circuit-breaker.html).
