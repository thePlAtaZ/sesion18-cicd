# Evidencias del primer paso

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

Los tests ejecutan la API en memoria con un proveedor simulado o con la demo.
El smoke arranca un servidor real en loopback con el proveedor de demo y lo
detiene al terminar. Su dirección y puerto son temporales y ya no están activos.
Los fallos de proveedor y timeout se comprueban mediante excepciones simuladas.

No se han realizado inferencias con un modelo de IA real ni desplegado recursos
en AWS. Estas evidencias tampoco acreditan una ejecución en GitHub Actions,
construcción Docker, despliegue remoto o rollback.
