# Sesión 18 - CI/CD y monitorización de una API de IA

**Alumno: Ernesto de la Plata.**

Repositorio: <https://github.com/thePlAtaZ/sesion18-cicd>

He preparado un clasificador de incidencias con FastAPI, pruebas automáticas,
construcción Docker y workflows de publicación, despliegue y recuperación.
Los resultados y las evidencias del laboratorio se recogen en `INFORME-PRACTICA.md`.

**Estado final del laboratorio:** despliegues A y B comprobados, fallo detectado
y rollback a A verificado. Los recursos propios de AWS están retirados; las URLs
temporales ya no están activas. La suite final contiene 49 casos. Consulta el
[informe de la práctica](INFORME-PRACTICA.md) y `evidencias/09-verificacion-recursos.json`.

Este paso funciona en modo **demo**: usa reglas por palabras, sin consultar un
modelo de IA ni necesitar credenciales. Las pruebas verifican el contrato de la
API y el tratamiento de errores; no evalúan la calidad de un modelo real.

La validación local, los ensayos de fallo y las ejecuciones del pipeline tienen
evidencias separadas en `evidencias/`. Los resultados históricos se conservan
con sus fechas y no se confunden con una ejecución posterior en GitHub o AWS.

## Archivos

| Archivo | Responsabilidad |
|---|---|
| `app.py` | Crear la aplicación, atender las rutas, responder errores y registrar peticiones |
| `modelos.py` | Definir y validar la estructura de entrada y salida con Pydantic |
| `proveedor.py` | Interfaz del proveedor, errores controlados y clasificador de demo |
| `config.py` | Leer configuración desde variables de entorno |
| `tests/conftest.py` | Preparar un proveedor controlado y una aplicación nueva para cada test |
| `tests/test_api.py` | Comprobar respuestas HTTP, validación, errores y logs |
| `tests/test_config_y_demo.py` | Comprobar configuración y recorrido con la demo |
| `requirements.txt` | Versiones exactas de las dependencias de ejecución |
| `requirements-dev.txt` | Versiones exactas adicionales para tests y análisis |
| `requirements*.in` | Dependencias directas y rangos para futuras actualizaciones deliberadas |
| `pyproject.toml` | Opciones de pytest y Ruff |
| `evidencias/` | Resultados de la verificación local |

## Ejecutar en esta carpeta

Ya hay un entorno virtual `.venv` preparado con Python 3.12. No hace falta
activarlo ni cambiar la política de ejecución de PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

Para iniciar el servidor en el equipo local:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload --no-access-log
```

`app:app` significa «carga el objeto `app` del archivo `app.py`». `--reload`
reinicia el servidor cuando guardas cambios; se utiliza durante el desarrollo.
`--no-access-log` evita duplicar el registro HTTP: la aplicación ya escribe una
línea JSON por petición. Detén el servidor con `Ctrl+C`.

Con el servidor arrancado, abre `http://127.0.0.1:8000/docs` para probar las rutas
con la documentación interactiva. También puedes usar otra terminal:

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health'

$incidencia = @{ texto = 'No puedo acceder a mi cuenta ficticia.' } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/clasificar' -Method Post `
  -ContentType 'application/json; charset=utf-8' -Body $incidencia |
  ConvertTo-Json -Depth 5
```

En una copia nueva del proyecto, utiliza Python 3.12 para crear primero el entorno
e instalar los archivos con versiones exactas:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

En Linux, el ejecutable equivalente es `.venv/bin/python`. Los archivos de
dependencias fijan también las versiones transitivas. Este bloqueo es por versión;
todavía no incluye hashes de las descargas. La actualización de dependencias
requiere resolver los `.in`, revisar el resultado y repetir las comprobaciones.

## Contrato de la API

### GET /health

Devuelve `200` y anuncia la configuración del proceso:

```json
{
  "estado": "ok",
  "version": "desarrollo-local",
  "entorno": "local",
  "modo": "demo"
}
```

No consulta al proveedor. Indica que la aplicación responde, pero no garantiza
que el proveedor funcione. Por eso también probamos `/clasificar`.

### POST /clasificar

Entrada JSON con un único campo `texto`: cadena de 1 a 1000 caracteres después
de eliminar espacios exteriores. Se rechazan tipos incorrectos y campos extra.

```json
{"texto": "No puedo acceder a mi cuenta ficticia."}
```

Ejemplo de respuesta de demo; el identificador cambia en cada petición:

```json
{
  "version": "desarrollo-local",
  "request_id": "identificador-uuid-de-la-peticion",
  "modo": "demo",
  "resultado": {
    "categoria": "acceso",
    "prioridad": "media",
    "respuesta": "Demo local: revisa la incidencia con el equipo de soporte."
  }
}
```

Categorías admitidas: `acceso`, `facturacion`, `tecnica`, `otra`. Prioridades:
`alta`, `media`, `baja`. La demo busca palabras en el texto; sus reglas no
representan una evaluación semántica de la incidencia.

### Errores

| HTTP | Código | Situación |
|---|---|---|
| 422 | `entrada_invalida` | JSON, texto o campos incorrectos; no se consulta al proveedor |
| 502 | `fallo_proveedor` | El proveedor comunica un fallo |
| 502 | `salida_proveedor_invalida` | La salida del proveedor incumple el contrato |
| 504 | `tiempo_agotado` | El proveedor comunica que ha agotado su plazo |
| 500 | `error_interno` | Ocurre una excepción inesperada |

Estos errores contienen `version`, `request_id` y `error` con `codigo` y
`mensaje`. No contienen `resultado` ni los detalles privados de la excepción.
Las rutas inexistentes conservan el error 404 estándar de FastAPI.

Aquí usamos `422` para errores de entrada, a diferencia del `400` que definimos
para la Lambda de S17. Es el contrato elegido para esta aplicación FastAPI.

## Cómo funciona el código

1. `crear_app()` lee la configuración y selecciona `ProveedorDemo` por defecto.
2. El middleware asigna un `request_id` y empieza a medir la duración.
3. FastAPI valida el JSON con el modelo `Incidencia`. Si falla, devuelve `422`
   antes de entrar en la función de la ruta.
4. La ruta llama a `await clasificador.clasificar(incidencia.texto)`.
5. `Clasificacion.model_validate(datos)` comprueba también la salida del proveedor.
6. La ruta devuelve el resultado validado o un error controlado.
7. El middleware añade la cabecera `x-request-id` y escribe el registro JSON.

El registro incluye fecha UTC, identificador, versión, entorno, modo, método,
ruta, estado HTTP, duración y código de error. Para un fallo inesperado añade
el tipo de excepción. No registra el texto de la incidencia, las cabeceras ni
el mensaje privado de la excepción. La duración es de procesamiento en la
aplicación, no una medición de latencia de red del cliente.

`crear_app(configuracion, proveedor)` permite proporcionar otros objetos. Así
cada test puede usar una app aislada y decidir exactamente qué hará el proveedor.
El adaptador opcional `ProveedorBedrock` implementa esa misma interfaz para un
modelo real. Sus tests usan respuestas del SDK simuladas, sin consumir inferencias.

## Cómo funcionan los tests

`TestClient` envía peticiones a la app en memoria: no necesitas iniciar Uvicorn
ni abrir un puerto para ejecutar pytest. Sigue pasando por las rutas, la
validación y el middleware de FastAPI.

En `conftest.py`, `AsyncMock(spec=Proveedor)` crea un proveedor simulado. Por
defecto devuelve una clasificación conocida. Cada test puede cambiarla o hacer
que lance una excepción con `side_effect`.

Ejemplo conceptual del test de fallo:

```python
proveedor.clasificar.side_effect = ErrorProveedor("detalle privado")
respuesta = cliente.post("/clasificar", json={"texto": "Mi cuenta falla."})
assert respuesta.status_code == 502
assert "resultado" not in respuesta.json()
```

El test exige que la API reconozca el fallo. Si una modificación devolviera
`200` con una clasificación inventada, este test fallaría. Es una de las
comprobaciones que llevaremos a GitHub Actions.

`@pytest.mark.parametrize` ejecuta la misma comprobación con distintas entradas;
por eso el número de casos ejecutados es mayor que el número de funciones de test.
`caplog` captura los registros para comprobar su contenido. `monkeypatch` permite
cambiar variables de entorno durante un test y restaura después su estado.

Los tests incluyen JSON incorrecto, texto vacío, tipos incorrectos, límites de
longitud, respuestas válidas, fallos, timeout simulado, salida inválida, error
inesperado, correlación de logs y configuración local/staging. Otros casos
recorren la aplicación con el proveedor de demo, sin sustituirlo por un mock.

## Configuración del servicio

| Variable | Predeterminado | Uso |
|---|---|---|
| `APP_ENV` | `local` | `local` o `staging` |
| `APP_VERSION` | `desarrollo-local` | Versión anunciada en respuestas y logs |
| `API_MODE` | `demo` | `demo` o adaptador opcional `real` con Bedrock |
| `BEDROCK_MODEL_ID` | Vacío | Modelo o perfil de inferencia, obligatorio en modo real |
| `AWS_REGION` | Vacío | Región del cliente Bedrock, obligatoria en modo real |

Ejemplo para comprobar la configuración de staging en local:

```powershell
$env:APP_ENV = 'staging'
$env:APP_VERSION = 'ensayo-local-a'
$env:API_MODE = 'demo'
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Esto cambia la configuración del proceso local; no despliega recursos en AWS.
Para recuperar los valores predeterminados en esa terminal:

```powershell
Remove-Item Env:APP_ENV, Env:APP_VERSION, Env:API_MODE -ErrorAction SilentlyContinue
```

`.env.example` es una plantilla documental, no se carga automáticamente.
En modo demo no se necesitan credenciales. Para el adaptador real se requieren
modelo y región externos al código y una identidad temporal con permiso
`bedrock:InvokeModel` sobre el modelo o perfil elegido. En el ensayo de CI y
staging utilizo exclusivamente la demo. El rol de la tarea de ese ensayo no
incluye permisos de inferencia; activar el adaptador real exige configurar un
rol de tarea apropiado o un perfil local autorizado, sin escribir claves en Git.

El adaptador Bedrock fija conexión a 2 s, lectura a 10 s y un único intento del
SDK. Su traducción a `504` se verifica con una excepción simulada, sin provocar
un timeout real del servicio. La inyección `SIMULAR_FALLO_PROVEEDOR=true` solo se admite con
`APP_ENV=staging`: mantiene `/health` disponible y hace que la clasificación
devuelva `502`, para ensayar la vigilancia y la recuperación.

## CI y protección de main

`ci.yml` ejecuta Calidad, Tests e Imagen Docker en cada PR hacia `main`. El check
`CI obligatoria` exige el éxito de los tres. La publicación desde `main` reutiliza
el mismo workflow sobre el commit integrado.

El ruleset `.github/rulesets/main.json` exige PR y `CI obligatoria`, prueba con la
base actualizada y prohíbe borrado y force push. No concede bypass. En este
repositorio individual no exijo la aprobación de otra persona, pero sí los checks.
Guardar el JSON en Git no activa la protección: debe aplicarse y verificarse en
GitHub. Las PR solo reciben `contents: read`, sin credenciales AWS ni OIDC.

Para repetir el defecto sin modificar el código correcto:

```powershell
.\.venv\Scripts\python.exe scripts/demostrar_bloqueo.py
```

El script utiliza una copia en `tmp/`, oculta un fallo del proveedor y devuelve
una clasificación inventada. Los tests deben fallar aunque análisis y formato
pasen. El parche se conserva en `cambios/01-ocultar-fallo-proveedor.patch`.

## Imagen, publicación y despliegue

```text
PR -> Calidad + Tests + Imagen/smoke -> CI obligatoria -> main
main -> mismas comprobaciones -> imagen validada -> ECR -> release con digest
workflow_dispatch desde main -> ECS/Fargate por digest -> smoke HTTP
vigilancia -> petición funcional -> CloudWatch -> detección -> rollback por digest
```

La imagen que pasa el smoke se conserva como artefacto del workflow y se publica
sin reconstruirla. La base está fijada por digest y todas las acciones externas
por SHA completo verificado. ECR utiliza tags inmutables `sha-<commit>`.

`publicar.yml` publica únicamente tras superar CI y guarda `entrega.json` en una
release. `staging.yml` recibe un SHA completo y la acción `desplegar`, `rollback`
o `fallo`. Exige una release y una ejecución correcta de publicación, contrasta
su digest con ECR y despliega `repositorio@sha256:...` sin reconstruir.

La tarea Fargate usa 0,25 vCPU, 512 MiB y un usuario sin privilegios. El servicio
tiene mínimo sano del 100 %, máximo del 200 % y circuit breaker con rollback.
Tras estabilizarse se comprueban revisión, digest ejecutado y versión HTTP; que
el servicio quede estable tras volver automáticamente a otra versión no basta.

El laboratorio utiliza una IP pública temporal de la tarea y permite el puerto
8000 solo desde la IP /32 del ejecutor. No instala un balanceador ni acredita
ausencia de cortes. La URL cambia al sustituir la tarea y no es una URL de producción.

## OIDC y recursos propios

`scripts/configurar_github.py` configura exclusivamente `thePlAtaZ/sesion18-cicd`.
El environment `staging` permite únicamente la rama `main`. `oidc.yml` muestra
solo el `sub` real, `aud` e identificador del repositorio, sin publicar el token.

`aws/laboratorio.py` comprueba la cuenta `398915901237`, región `eu-north-1`, y
crea ECR, un cluster y servicio ECS, un grupo de seguridad, logs, métricas,
dashboard y roles dedicados. Reutiliza la VPC por defecto sin modificarla.
Las herramientas de operación están fijadas en `requirements-ops.txt`. Sus scripts
no se incluyen en la imagen; el SDK también es dependencia del adaptador Bedrock.

La confianza exige `aud=sts.amazonaws.com` y el `sub` exacto observado para el
repositorio y `environment:staging`, incluidos los IDs inmutables si los emite
GitHub. No se usa un `sub` de rama para un job que declara un environment.

Los jobs autorizados obtienen credenciales temporales mediante OIDC. Su rol puede
publicar en el ECR propio y operar el servicio S18; no administra IAM ni elimina
recursos. Las variables no secretas `AWS_ROLE_ARN`, `ECR_REPOSITORY`, `LAB_CONFIG`
y `LAB_ENABLED` configuran los workflows. En local se usa una sesión temporal de
`aws login`. Claves, cachés y materiales de clase quedan fuera del repositorio.

## Observación y recuperación

El ensayo utiliza dos imágenes, A y B, con commit y digest distintos. Tras probar
B correctamente, la acción `fallo` activa una indisponibilidad simulada del
proveedor por configuración exclusiva de staging. No modifica la imagen ni
añade una ruta pública para provocar errores.

La vigilancia prueba `/clasificar`, obtiene el `request_id` y busca su registro
en CloudWatch. Un 5xx hace terminar el workflow en rojo aunque `/health` responda.
El dashboard muestra peticiones, errores y p95 de procesamiento. La alarma de
errores no tiene acciones de notificación: no afirmo que envíe un correo.

El rollback recupera el digest A previamente validado y comprueba la versión y
la clasificación. `vigilancia.yml` permite ejecución manual y cada hora mientras
`LAB_ENABLED=true`. La muestra del ensayo no equivale a un SLA ni a una prueba de carga.

## Plan de protección de datos

La API es stateless y no necesita una base de datos. Para una versión con datos
aplicaría estas medidas:

- Desplegar primero en staging y después dirigir una pequeña parte del tráfico
  a la versión nueva, con un balanceador. Aumentarla solo si errores y latencia
  cumplen los umbrales definidos; volver atrás si empeoran.
- Aplicar migraciones expand/contract: añadir campos compatibles, mantener la
  lectura de la versión anterior y retirar estructuras antiguas en otra entrega.
- Hacer copia antes de cambiar datos, definir RPO/RTO y ensayar la restauración
  en un entorno aislado con comprobaciones de integridad y consultas.

Como punto de partida propondría un canary del 10 % durante cinco minutos,
con parada si los 5xx superan el 1 % o el p95 empeora más del 20 % frente a la
versión anterior con una muestra suficiente. Para datos propondría RPO de 24 h
y RTO de una hora, que habría que validar mediante restauraciones. Son objetivos
del plan, no umbrales ni tiempos acreditados por este ensayo.

Volver a una imagen antigua no revierte una migración ni restaura los datos.
Estas medidas son un plan; no presento una restauración de base de datos como
ejecutada porque la práctica no la necesita.

## Limpieza

Después de descargar las evidencias y comprobar la recuperación:

```powershell
.\.venv\Scripts\python.exe scripts/configurar_github.py retirar-aws
.\.venv\Scripts\python.exe aws/laboratorio.py limpiar
```

La primera orden desactiva la operación programada; la segunda elimina únicamente
los recursos S18 registrados: servicio, cluster, imágenes y repositorio ECR,
grupo de seguridad propio, logs, dashboard, alarma y roles dedicados. Conserva la
VPC por defecto y los archivos de entrega. Las revisiones de tareas se desregistran.
La evidencia final es `evidencias/09-limpieza.json`.

No ejecutar `limpiar` antes de exportar los logs: su eliminación es definitiva.
Para repetir un laboratorio retirado, conservar primero las evidencias históricas
y preparar un manifiesto nuevo; el script rechaza reutilizar uno marcado como retirado.

## Documentación de apoyo

- [Tests con FastAPI y TestClient](https://fastapi.tiangolo.com/tutorial/testing/)
- [Modelos de entrada en FastAPI](https://fastapi.tiangolo.com/tutorial/body/)
- [Mocks y variables de entorno en pytest](https://docs.pytest.org/en/stable/how-to/monkeypatch.html)
