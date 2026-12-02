# Interfaz del asistente

Interfaz Streamlit del nivel 4. Solo utiliza `URL_BACKEND` y `CLAVE_API`; no copies claves de OpenAI o LangSmith aquí. El archivo privado de esta carpeta se carga explícitamente, sin buscar el `.env` del backend.

## Iniciar

Desde la raíz del proyecto ejecuta `iniciar_frontend.cmd` en una terminal, con el backend ya iniciado en otra. Abre `http://127.0.0.1:8501`.

También puedes ejecutar desde esta carpeta:

```powershell
uv run --locked streamlit run app.py --server.address 127.0.0.1
```

Si necesitas configurar las rutas de uv de este workspace, usa las mismas variables UV_CACHE_DIR y UV_PYTHON_INSTALL_DIR indicadas en el README del backend. Cada entorno se instala con `uv sync --locked`.

## Uso

- Selecciona un perfil ficticio y escribe una consulta. Cambiar el perfil inicia otra conversación y limpia la pantalla.
- Revisa los pasajes de la respuesta en Revisar fuentes; una fuente recuperada no garantiza que toda la respuesta esté respaldada.
- En los avisos, revisa el contenido exacto y aprueba o rechaza cada acción. El estado registrado proviene del backend.
- Puedes evaluar una respuesta desde su formulario. La opinión se guarda localmente en este nivel.
- Conserva el código del hilo para usar Recuperar estado con el mismo perfil. Nueva conversación no borra la anterior.
- Ante un resultado de red no confirmado, la aplicación no reenvía automáticamente el pedido. Recupera el estado primero. Ante una consulta fallida, inicia una conversación nueva; el hilo previo se conserva para revisión.

El backend debe estar iniciado y el secreto compartido debe coincidir. Desde backend puedes ejecutar `uv run --locked preparar_acceso_local.py` para preparar ambos archivos privados sin revelar sus valores.

## Verificación

```powershell
uv run --locked python -m unittest discover -s tests -v
```

Las pruebas de AppTest validan componentes y acciones sin navegador. El recorrido `python -m tests.smoke_web_real --remoto` requiere el backend iniciado, realiza llamadas a OpenAI y simula la aprobación de un aviso; no es una autorización laboral real ni un envío de correo.

