"""Qué demuestra: transportar solo el índice público, sin memoria de usuarios.
Concepto del sílabo: preparación reproducible de los recursos del servicio.
Cómo se ejecuta: uv run --locked preparar_indice_despliegue.py [--restaurar]
"""

import argparse
import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from asistente.configuracion import BACKEND, DOCUMENTOS, MODELO_EMBEDDINGS
from asistente.utils.documentos import huella

ARCHIVO = BACKEND / "recursos" / "indice_normativa.zip"
TABLAS = {"configuracion", "store_migrations", "store", "vector_migrations", "store_vectors"}


def verificar(ruta):
    db = sqlite3.connect(Path(ruta).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        tablas = {f[0] for f in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tablas != TABLAS:
            raise ValueError("El archivo contiene tablas ajenas al índice público.")
        if {f[0] for f in db.execute("SELECT DISTINCT prefix FROM store")} != {"normativa"}:
            raise ValueError("El archivo contiene otro espacio de datos.")
        if {f[0] for f in db.execute("SELECT DISTINCT prefix FROM store_vectors")} != {"normativa"}:
            raise ValueError("El archivo contiene otros vectores.")
        configuracion = dict(db.execute("SELECT clave,valor FROM configuracion"))
        if configuracion.get("estado") != "listo" or configuracion.get("huella") != huella():
            raise ValueError("Índice no listo o incompatible con corpus/modelo.")
        permitidas = {p.name for p in DOCUMENTOS.iterdir() if p.suffix.lower() in (".pdf", ".md")}
        filas = list(db.execute("SELECT value FROM store"))
        if not filas or any(json.loads(f[0]).get("fuente") not in permitidas for f in filas):
            raise ValueError("Hay contenido sin una fuente del corpus.")
        return len(filas)
    finally:
        db.close()


def empaquetar():
    origen = BACKEND / "documentos.db"
    fragmentos = verificar(origen)
    ARCHIVO.parent.mkdir(exist_ok=True)
    temporal = ARCHIVO.parent / f".indice-{uuid4()}.db"
    try:
        with closing(sqlite3.connect(origen.resolve().as_uri() + "?mode=ro", uri=True)) as fuente:
            with closing(sqlite3.connect(temporal)) as copia:
                fuente.backup(copia)
        contenido = temporal.read_bytes()
        manifiesto = {"huella": huella(), "sha256": hashlib.sha256(contenido).hexdigest(),
                      "modelo_embeddings": MODELO_EMBEDDINGS, "fragmentos": fragmentos,
                      "contenido": "Solo normativa pública y política ficticia; sin conversaciones."}
        with zipfile.ZipFile(ARCHIVO, "w", compression=zipfile.ZIP_DEFLATED) as zip:
            zip.writestr("documentos.db", contenido)
            zip.writestr("manifiesto.json", json.dumps(manifiesto, ensure_ascii=False, indent=2))
    finally:
        temporal.unlink(missing_ok=True)
    print(f"Índice público preparado: {fragmentos} fragmentos; {ARCHIVO.stat().st_size} bytes.")


def restaurar():
    destino = BACKEND / "documentos.db"
    if destino.exists():
        print(f"Índice existente compatible: {verificar(destino)} fragmentos; no se reemplazó.")
        return
    with zipfile.ZipFile(ARCHIVO) as zip:
        if set(zip.namelist()) != {"documentos.db", "manifiesto.json"}:
            raise ValueError("Paquete de índice no reconocido.")
        if zip.getinfo("documentos.db").file_size > 30_000_000:
            raise ValueError("Índice mayor al previsto para este corpus.")
        manifiesto = json.loads(zip.read("manifiesto.json"))
        contenido = zip.read("documentos.db")
    if manifiesto["huella"] != huella() or hashlib.sha256(contenido).hexdigest() != manifiesto["sha256"]:
        raise ValueError("El índice no corresponde al corpus/modelo o no conserva su integridad.")
    temporal = BACKEND / f".indice-{uuid4()}.db"
    try:
        temporal.write_bytes(contenido)
        cantidad = verificar(temporal)
        if cantidad != manifiesto["fragmentos"]:
            raise ValueError("El número de fragmentos no coincide.")
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)
    print(f"Índice público restaurado: {cantidad} fragmentos; sin consumir embeddings.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--restaurar", action="store_true")
    args = parser.parse_args()
    restaurar() if args.restaurar else empaquetar()
