"""Prepara el secreto compartido del frontend y el backend.

Qué demuestra: configurar el acceso sin exponer ni copiar claves de proveedores.
Concepto del sílabo: configuración de un agente como servicio.
Cómo se ejecuta:
    uv run --locked preparar_acceso_local.py
"""

import os
import secrets

from dotenv import dotenv_values, set_key

from asistente.configuracion import BACKEND, PROYECTO


def main():
    clave = os.getenv("CLAVE_API") or secrets.token_urlsafe(32)
    backend_env = BACKEND / ".env"
    if not os.getenv("CLAVE_API"):
        backend_env.touch(exist_ok=True)
        set_key(str(backend_env), "CLAVE_API", clave)
    frontend_env = PROYECTO / "frontend" / ".env"
    frontend_env.touch(exist_ok=True)
    valores = dotenv_values(frontend_env, encoding="utf-8-sig")
    if valores.get("CLAVE_API") != clave:
        set_key(str(frontend_env), "CLAVE_API", clave)
    if not valores.get("URL_BACKEND"):
        set_key(str(frontend_env), "URL_BACKEND", "http://127.0.0.1:8000")
    print("Acceso local configurado. No se muestran secretos ni se modifica el .env original.")


if __name__ == "__main__":
    main()
