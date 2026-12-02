"""Carga de PDF por página e índice vectorial SQLite, sin indexar al importar."""

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.store.sqlite import SqliteStore
from pypdf import PdfReader

from asistente.configuracion import BACKEND, DOCUMENTOS, MODELO_EMBEDDINGS

ESPACIO = ("normativa",)
DIMENSIONES = 1536
PARTIDOR = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=150)


def huella(carpeta=DOCUMENTOS):
    resumen = hashlib.sha256()
    resumen.update(f"v1|{MODELO_EMBEDDINGS}|{DIMENSIONES}|800|150".encode())
    for ruta in sorted(Path(carpeta).iterdir()):
        if ruta.suffix.lower() in (".pdf", ".md"):
            resumen.update(ruta.name.encode())
            resumen.update(ruta.read_bytes())
    return resumen.hexdigest()


def cargar(carpeta=DOCUMENTOS):
    documentos = []
    for ruta in sorted(Path(carpeta).iterdir()):
        if ruta.suffix.lower() == ".pdf":
            for numero, pagina in enumerate(PdfReader(ruta).pages, 1):
                texto = pagina.extract_text() or ""
                if texto.strip():
                    documentos.append(Document(page_content=texto, metadata={"fuente": ruta.name, "pagina": numero}))
        elif ruta.suffix.lower() == ".md":
            seccion = "Introducción"
            partes = re.split(r"(?m)^## ", ruta.read_text(encoding="utf-8-sig"))
            for numero, parte in enumerate(partes):
                if numero:
                    seccion = parte.splitlines()[0].strip()
                documentos.append(Document(page_content=parte, metadata={"fuente": ruta.name, "seccion": seccion}))
    return PARTIDOR.split_documents(documentos)


def referencia(valor):
    ubicacion = f"p. {valor['pagina']}" if "pagina" in valor else f"sección {valor['seccion']}"
    return f"[{valor['fuente']}, {ubicacion}]"


def conectar_indice(ruta):
    motor = sqlite3
    if not hasattr(motor.Connection, "enable_load_extension"):
        from pysqlite3 import dbapi2 as motor
    return motor.connect(ruta, check_same_thread=False, isolation_level=None)


class Indice:
    def __init__(self, ruta=None, embeddings=None, crear=False, carpeta=DOCUMENTOS):
        self.ruta = Path(ruta or BACKEND / "documentos.db")
        self.carpeta = Path(carpeta)
        if not crear and not self.ruta.exists():
            raise ValueError("Falta el índice. Ejecuta paso1_indexar_normativa.py.")
        self.conexion = conectar_indice(self.ruta)
        self.conexion.execute("CREATE TABLE IF NOT EXISTS configuracion (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
        self.embeddings = embeddings or OpenAIEmbeddings(model=MODELO_EMBEDDINGS, dimensions=DIMENSIONES,
                                                         request_timeout=45, max_retries=2)
        self.base = SqliteStore(self.conexion, index={"dims": DIMENSIONES, "embed": self.embeddings,
                                                     "text_fields": ["texto"], "distance_type": "cosine"})
        self.base.setup()
        self.umbral = None
        if not crear:
            if self.leer("huella") != huella(self.carpeta) or self.leer("estado") != "listo":
                self.close()
                raise ValueError("Índice incompatible o sin calibrar. Repite el paso 1.")
            self.umbral = float(self.leer("umbral"))

    def leer(self, clave):
        fila = self.conexion.execute("SELECT valor FROM configuracion WHERE clave=?", (clave,)).fetchone()
        return fila[0] if fila else None

    def guardar(self, clave, valor):
        self.conexion.execute("INSERT OR REPLACE INTO configuracion VALUES (?,?)", (clave, str(valor)))

    def indexar(self):
        firma = huella(self.carpeta)
        if self.leer("huella") not in (None, firma):
            raise ValueError("El corpus o modelo cambió. Usa una ruta nueva para reconstruir el índice.")
        self.guardar("huella", firma)
        self.guardar("estado", "indexando")
        fragmentos = cargar(self.carpeta)
        for numero, fragmento in enumerate(fragmentos, 1):
            valor = {"texto": fragmento.page_content, **fragmento.metadata}
            clave = hashlib.sha256(json.dumps(valor, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            if self.base.get(ESPACIO, clave) is None:
                self.base.put(ESPACIO, clave, valor)
            if numero % 50 == 0 or numero == len(fragmentos):
                print(f"Fragmentos guardados: {numero}/{len(fragmentos)}", flush=True)
        return len(fragmentos)

    def buscar(self, consulta, filtrar=True):
        encontrados = self.base.search(ESPACIO, query=consulta, limit=4)
        return [{"puntaje": r.score, **r.value} for r in encontrados
                if not filtrar or (self.umbral is not None and r.score >= self.umbral)]

    def close(self):
        self.conexion.close()

