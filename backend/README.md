# Backend del asistente

Desde esta carpeta:

```powershell
$raizModulo = (Resolve-Path '..\..\..').Path
$env:UV_CACHE_DIR = Join-Path $raizModulo '.uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $raizModulo '.uv-python'
uv sync --locked
uv run paso0_verificar_entorno.py
uv run paso0_verificar_entorno.py --remoto
```

Las dos variables iniciales reutilizan el Python y la caché instalados en este workspace.

El diagnóstico remoto comprueba chat con una herramienta de prueba, embeddings, acceso al modelo juez, lectura de datasets en LangSmith y feriados. Las comprobaciones de escritura de datasets y trazas quedan para el nivel 5. Los errores se muestran mediante su tipo y estado HTTP, sin imprimir credenciales ni respuestas de error completas.

La configuración privada existente se lee desde `../.env`. Puedes añadir un `.env` en esta carpeta para definir valores locales: las variables del proceso tienen prioridad sobre este archivo, y este archivo tiene prioridad sobre el de la raíz.

## Agente local del nivel 3

```powershell
uv run --locked paso2_probar_agente.py
```

`asistente/agent.py` arma el grafo, `utils/tools.py` define las ocho herramientas y `utils/documentos.py` administra el índice. `local.py` coordina la sesión, los hilos y las decisiones persistidas; `almacen.py` conserva los avisos simulados de manera idempotente. `privacidad.py` rechaza patrones conocidos antes de invocar el agente; ese filtro no es exhaustivo.

Las bases `estado/memoria.db`, `estado/preferencias.db` y `estado/registro.db` son privadas. `documentos.db` contiene únicamente el corpus público y de ejemplo. La importación de módulos no indexa documentos ni llama al modelo.

Para ejecutar los controles sin consumo de API:

```powershell
uv run --locked python -m unittest discover -s tests -v
```

El ensayo con modelo real es independiente y consume API:

```powershell
uv run --locked python -m tests.smoke_modelo_real --remoto
```

Usa datos ficticios y una decisión de aprobación simulada por el programa. No equivale al banco formal de 20 escenarios. Sus resultados y limitaciones están en `../../evidencias/NIVEL3_AGENTE_LOCAL.md`.

Para indexar por primera vez: `uv run --locked paso1_indexar_normativa.py`. Si cambia el corpus o el modelo de embeddings, conserva una copia del índice anterior y reconstruye en un archivo nuevo; la clase `Indice` admite una ruta explícita. No reutilices vectores de modelos distintos.

## API local del nivel 4

Desde esta carpeta puedes ejecutar `uv run --locked fastapi dev api/main.py`. Desde la raíz del proyecto también puedes usar `iniciar_backend.cmd`, que utiliza directamente el entorno instalado y escucha solo en 127.0.0.1:8000.

| Ruta | Función |
|---|---|
| `GET /salud` | Preparación de recursos locales, sin llamadas pagadas al modelo. |
| `POST /preguntar` | Consulta por perfil e hilo; acepta solicitud_id para reconocer reenvíos. |
| `POST /decidir_aviso` | Decisión individual sobre un aviso congelado en servidor. |
| `GET /conversacion` | Recuperación de historial, fuentes recientes y acciones pendientes por perfil e hilo. |
| `POST /feedback` | Opinión local sobre una respuesta completa del mismo hilo. |

Las rutas protegidas utilizan `X-API-Key`. En `/docs`, usa Authorize con el secreto privado `CLAVE_API`; nunca pongas esa clave en la URL o en una captura. En `production`, la ausencia de ese secreto impide habilitar el servicio. Los errores de validación no reflejan el contenido de entrada.

Cada pregunta o decisión utiliza un UUID de solicitud. Reenviar el mismo pedido devuelve la respuesta guardada; reutilizarlo con otro contenido se rechaza. Si una conexión se corta, recupera el estado antes de enviar otro pedido. El historial recuperado excluye mensajes de herramientas y bloques internos del modelo.

`preparar_acceso_local.py` configura el secreto compartido sin mostrarlo y preserva las otras variables privadas. El feedback queda en la tabla opiniones de `estado/registro.db` y se sincroniza con la traza cuando LangSmith está habilitado. `run_id` proviene de una invocación trazada; queda nulo si el trazado está desactivado o falla antes de crear la traza.

El recurso del agente se abre y cierra con el ciclo de vida de FastAPI. La aplicación puede responder salud 503 si falta el índice o la configuración; son recursos locales, no una comprobación de disponibilidad del proveedor.

El adaptador de Agent Server sigue sujeto a la decisión de alojamiento. La web usa FastAPI; no se exportará un grafo que omita la aprobación persistente del servicio.

## Nivel 5

`observabilidad.py` aplica filtros a entradas, salidas y metadatos antes de enviarlos a LangSmith. Son filtros de patrones, no una anonimización exhaustiva. Las preguntas se validan antes de persistir o abrir una traza. No se trazan encabezados HTTP. `consulta_id` se conserva al reanudar una aprobación; cada invocación tiene un `run_id` propio. Los reenvíos HTTP cacheados no vuelven a ejecutar ni trazar el agente.

El feedback utiliza la asociación respuesta/traza almacenada en servidor. Una opinión repetida actualiza el mismo identificador en LangSmith. Una falla remota mantiene la opinión local y devuelve `destino=local_pendiente_langsmith`; puede reenviarse desde el formulario. No existe todavía un trabajador de sincronización automática.

Scripts: paso3 configura el agente externo y ambiente local; paso4 ejecuta los 20 escenarios de `datos/escenarios_evaluacion.json`; paso5 añade el juicio sobre las mismas salidas; paso6 inspecciona trazas mediante las APIs SmithDB actuales. El número del script no es el nivel de trabajo. Los resultados JSON se conservan en `datos/evaluaciones/`; las bases de ensayo quedan separadas en `.pruebas_temporales/` y se excluyen de la entrega.

El experimento usa una repetición y concurrencia uno. Las decisiones son programadas para avisos ficticios. Los feriados son una muestra fija contrastada con Nager.Date o una falla inducida; no miden disponibilidad real de la API. Los controles de fechas examinan la salida de herramientas. Las comprobaciones de citas y patrones son limitadas: no demuestran sustento semántico. Las referencias y discrepancias del juez requieren revisión del estudiante.

Fuente técnica: [observabilidad](https://docs.langchain.com/langsmith/observability-quickstart), [filtrado](https://docs.langchain.com/langsmith/mask-inputs-outputs), [experimentos](https://docs.langchain.com/langsmith/evaluate-llm-application) y [lectura SmithDB](https://docs.langchain.com/langsmith/smithdb-sdk-migration-runs).

