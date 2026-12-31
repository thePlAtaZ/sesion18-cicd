# Evidencias de la práctica S18

| Archivo | Qué acredita |
|---|---|
| `01-verificacion-local.json` | Fecha UTC, versión de Python, resultados y dependencias instaladas |
| `01-tests-locales.xml` | Informe JUnit con los 38 casos de prueba |
| `01-tests.txt` | Salida de pytest |
| `01-analisis.txt` | Resultado de Ruff para el análisis del código |
| `01-formato.txt` | Resultado de Ruff para el formato |
| `01-dependencias.txt` | Comprobación de compatibilidad con pip |
| `02-smoke-http.json` | Respuestas de Uvicorn por HTTP local: salud, clasificación y rechazo |
| `02-logs-http.jsonl` | Registros JSON correlacionados con esas tres peticiones |

Los archivos 01 y 02 corresponden al primer corte local de 38 casos. Se conservan
como evidencia histórica; la suite final y la CI posterior incluyen 49 casos.
No se han realizado inferencias de pago: CI y staging utilizan proveedores
simulados o la demo, y el adaptador Bedrock se prueba con respuestas del SDK simuladas.

| Prefijo o carpeta | Evidencia posterior |
|---|---|
| `03-*` | Referencias oficiales fijadas, validación de workflows y smoke reutilizable |
| `04-*` | Defecto local y PR #1 real con Tests y CI obligatoria fallidos y merge bloqueado |
| `05-*` | Reglas de main, environment, identidad OIDC observada, roles y manifiesto AWS |
| `06-*` | Publicaciones y despliegues correctos de las versiones A y B |
| `07-*` | Inyección del fallo, vigilancia en rojo, correlación y corrección de paginación |
| `08-*` | Secuencia completa, rollback, vigilancia recuperada, logs, métricas y panel CloudWatch |
| `09-*` | Eliminación de recursos y verificación independiente posterior |
| `10-*` | Verificación local final de tests, análisis, formato y dependencias |
| `ejecuciones/<run_id>/` | Artefactos descargados de las ejecuciones reales de GitHub Actions |
| `versiones/A/` y `versiones/B/` | Manifiestos de las releases con commit y digest |

La primera vigilancia detectó el 502 pero su lector no recorrió las páginas
vacías de CloudWatch. Su informe original se conserva intacto. La correlación
posterior y la nueva ejecución con paginación acreditan el log; el rollback y
la vigilancia en verde utilizan el lector corregido.

Los endpoints e identificadores documentan un laboratorio ya retirado. Las
políticas no contienen credenciales. Para repetirlo, conserva antes estas
evidencias históricas y prepara un manifiesto de recursos nuevo.
