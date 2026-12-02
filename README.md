# Asistente de Riesgo de Modelos

Piloto académico del trabajo final del Módulo 3, continuación del Módulo 2. Consulta normativa con citas, inventario ficticio, vencimientos, feriados y preferencias por analista. Los avisos se registran en SQLite después de una aprobación y no envían correos reales.

- `backend/`: FastAPI, agente LangChain/LangGraph, herramientas y RAG.
- `frontend/`: chat Streamlit con fuentes, recuperación de conversaciones, decisiones y feedback.
- LangSmith: trazas, experimentos y métricas por ambiente.
- Modelos OpenAI configurables: conversación, embeddings y juez.

Requiere Python 3.12. Instala cada parte desde su carpeta con `uv sync --locked`. Configura las claves únicamente en archivos privados `.env` o en las variables de los servicios; los `.env.example` muestran los nombres. El frontend utiliza `URL_BACKEND` y `CLAVE_API`, sin claves del proveedor.

Desde backend, prepara el índice ya incluido, sin nuevas llamadas de embeddings:

```powershell
uv run --locked preparar_indice_despliegue.py --restaurar
uv run --locked preparar_acceso_local.py
uv run --locked uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Desde frontend:

```powershell
uv run --locked streamlit run app.py
```

Para publicar: [guía de despliegue](DESPLIEGUE.md). Render ejecuta el backend; Streamlit Community Cloud ejecuta la interfaz. LangSmith permite observar y evaluar. El índice distribuido contiene solo normativa pública y política ficticia, separado de la memoria de usuarios.

Los perfiles del piloto son ficticios. El filtro de datos sensibles no es exhaustivo. Las preferencias, conversaciones y aprobaciones requieren conservar su almacenamiento; Render Free puede perder los cambios de disco al reiniciar o suspender el servicio.

La primera evaluación aislada tuvo 17 de 20 casos que cumplen sus criterios de código. El juez dio corrección 4/6 y sustento 5/6 en normativa, con una discrepancia identificada del propio juez. Tres solicitudes de avisos quedaron en borrador sin activar la pausa: una prueba guiada sí comprobó el control y el registro aprobado. Estos resultados se conservaron para una comparación posterior; no equivalen a precisión general ni a mediciones de producción.

Apoyo de IA: utilicé asistencia de IA para desarrollar y revisar el prototipo.
