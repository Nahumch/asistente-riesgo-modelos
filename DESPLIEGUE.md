# Despliegue del piloto

Estado verificado del 1 de diciembre de 2026: backend y frontend Streamlit publicados en servicios separados Render Free, región Oregon. Frontend: https://asistente-riesgo-modelos-web.onrender.com. Backend: https://asistente-riesgo-modelos-api-itkf.onrender.com. El frontend se publicó en Render para permitir la prueba de usuario dentro del plazo; Streamlit Community Cloud queda como alternativa de alojamiento.

El Python nativo de Render no expone `enable_load_extension`; el índice utiliza `pysqlite3` solo cuando falta ese soporte. La dependencia Linux queda fijada en uv.lock y requirements.txt. La comparación focal v2 usa A01/A02/A03 y tres regresiones del mismo dataset, con fecha fija y estado aislado; no reemplaza la línea base de 20 escenarios.

La aceptación de Render + Streamlit fue confirmada por el estudiante el 1 de diciembre de 2026. LangSmith se utiliza para observar y evaluar este despliegue. El entorno `production` identifica el piloto académico publicado, con datos ficticios.

## 1. Repositorio

Se publicará solamente el proyecto, con `backend/`, `frontend/`, `render.yaml` y `.streamlit/` en la raíz del repositorio. No se subirá la carpeta del módulo ni los ejercicios de clase. Visibilidad propuesta: repositorio privado, concediendo acceso a Render y Streamlit.

Desde la carpeta de este proyecto:

```powershell
backend\.venv\Scripts\python.exe preparar_publicacion.py
```

El programa prepara una copia nueva identificada por su contenido en `Assignment/publicacion/` y un manifiesto de archivos. Excluye los `.env` privados, las bases de conversaciones, cachés y resultados vinculados a cuentas. Comprueba que las credenciales reales configuradas no estén en los archivos seleccionados. No crea un repositorio remoto ni hace un push. La copia es el contenido que debe subirse a GitHub.

El índice distribuido es `backend/recursos/indice_normativa.zip`. Contiene únicamente la base de normativa y su manifiesto. Se verifican tablas, espacio `normativa`, fuentes del corpus, huella e integridad. No incluye los archivos de `backend/estado/`. El build restaura el índice sin pagar nuevos embeddings. Si cambia el corpus o el modelo de embeddings, debe reconstruirse antes; no se reindexa al arrancar el servicio.

## 2. Render

Conecta GitHub a Render y selecciona el repositorio preparado. Puedes crear un Blueprint usando `render.yaml` o un Web Service con estos valores:

| Campo | Valor |
|---|---|
| Root Directory | `backend` |
| Runtime | Python |
| Plan | Free, para el piloto |
| Python | `3.12.14` mediante `PYTHON_VERSION` |
| Build Command | `pip install --require-hashes -r requirements.txt && python preparar_indice_despliegue.py --restaurar` |
| Start Command | `uvicorn api.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Health Check Path | `/salud` |
| Auto Deploy | Desactivado; publicar cambios deliberadamente |

Los `requirements.txt` de cada parte se exportaron de sus `uv.lock`, sin dependencias de desarrollo y con hashes. Se conservan los archivos de uv usados en clase.

En **Environment**, agrega los valores privados de `OPENAI_API_KEY`, `LANGSMITH_API_KEY` y `CLAVE_API` desde tus archivos privados. `CLAVE_API` debe ser la misma que se configure después en Streamlit. No publiques ni pegues estas claves en el informe o en el chat.

El Blueprint ya declara las otras variables:

```dotenv
PYTHON_VERSION=3.12.14
PYTHONUNBUFFERED=1
OPENAI_MODEL=gpt-6.1-terra
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_JUDGE_MODEL=gpt-6.2-sol
OPENAI_REASONING_EFFORT=medium
LANGSMITH_TRACING=true
LANGSMITH_AGENT_ID=asistente-riesgo-modelos
LANGSMITH_AGENT_ENVIRONMENT=production
VERSION_AGENTE=v1
```

Si tu cuenta requiere `LANGSMITH_WORKSPACE_ID` o un endpoint regional, utiliza los mismos que en la configuración local verificada. No establezcas a la vez el direccionamiento de agente y las variables antiguas de proyecto de LangSmith.

Después del build, conserva la URL `https://…onrender.com`. Comprueba `/salud`: debe responder 200, `ambiente=production`, `observabilidad=langsmith` y la revisión del código. Salud no hace inferencias pagadas ni confirma por sí sola la disponibilidad de OpenAI.

Render Free pierde cambios de disco al suspender/reiniciar o volver a desplegar. Las conversaciones y decisiones SQLite creadas durante el uso pueden perderse. Una aprobación cuyo estado se perdió no puede recuperarse para ejecutarla. No se promete persistencia bancaria. Un disco persistente o PostgreSQL requiere una decisión y configuración adicional; no se contratan automáticamente.

Fuentes: [FastAPI en Render](https://render.com/docs/deploy-fastapi), [Blueprint](https://render.com/docs/blueprint-spec), [Python](https://render.com/docs/python-version) y [límites de Free](https://render.com/docs/free).

## 3. Streamlit Community Cloud

1. Entra con la cuenta de GitHub que puede acceder al repositorio privado y autoriza su acceso.
2. Crea la aplicación desde ese repositorio y la rama de despliegue. Entry point: `frontend/app.py`.
3. En Advanced settings selecciona Python **3.12**. Las dependencias están junto al entry point en `frontend/requirements.txt`; la configuración visual está en `.streamlit/config.toml` en la raíz.
4. En **Secrets**, configura únicamente:

```toml
URL_BACKEND = "https://TU-SERVICIO.onrender.com"
CLAVE_API = "COPIAR-EL-MISMO-VALOR-PRIVADO-DEL-BACKEND"
```

5. Publica y conserva la URL de Streamlit. Comprueba el chat, las fuentes, la recuperación del hilo y el feedback. Para avisos, verifica una pausa real con los botones; una pregunta del modelo en el texto no equivale a esa pausa.

La interfaz no recibe claves de OpenAI o LangSmith. El archivo local `.env` no está en la copia de publicación; las variables configuradas en los servicios tienen prioridad.

Fuentes: [organización de archivos](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization), [dependencias](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies) y [secretos](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management).

## 4. Verificación y métricas

Con la URL real y la clave compartida configurada de forma privada, desde backend:

```powershell
uv run --locked paso8_verificar_despliegue.py --url https://TU-SERVICIO.onrender.com --remoto
uv run --locked paso7_metricas_de_produccion.py
```

El primer programa realiza tres consultas ficticias y una aprobación programada, sin correo real. Guarda solicitud y respuesta para inspeccionar fallos; no reintenta automáticamente una inferencia ante timeout. Un feedback de este recorrido se identifica como programado, no como evaluación humana. La comprobación usa una instrucción explícita de herramienta para el aviso, por lo que no elimina el fallo de los casos A01/A02/A03 de la línea base.

El segundo lee el ambiente `production` de LangSmith, sin ejecutar el modelo. Calcula volumen, errores finales, consultas pendientes, latencia activa p50/p95, tokens de chat, feedback y uso/incidencias de herramientas. Agrupa la pausa y reanudación mediante `consulta_id`, suma solamente el uso de nodos de modelo y evita duplicar tokens de padres e hijos. No mide espera humana ni incluye embeddings. Si faltan precios/costos reportados, deja el costo desconocido, no lo supone cero.

Mientras no existan trazas de producción, el tablero debe decirlo. Para comprobar el lector con el ambiente ya usado: `uv run --locked paso7_metricas_de_produccion.py --entorno local`. No se deben presentar esos resultados como mediciones de la web publicada.

## 5. Evidencias que se recogerán

- URL del backend y frontend, revisión de código y fecha/hora de Lima.
- Render en Live y `/salud` 200.
- Consulta real en la interfaz y su misma traza en LangSmith `production`.
- Al menos tres trazas con entradas, herramientas, resultados y latencia.
- Tablero con denominadores y ventana de observación, incluyendo fallos.
- Registro de la prueba de aviso con aprobación y sin correo real.

Los resultados locales del nivel 5 siguen separados. Las mejoras y comparaciones corresponden al nivel 7, después del siguiente conforme.
