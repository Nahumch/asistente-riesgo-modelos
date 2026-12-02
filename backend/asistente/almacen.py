"""Registro local de hilos, decisiones y avisos simulados en SQLite."""

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BLOQUEOS = {}
GUARDIA = threading.Lock()


def serializar(valor):
    return json.dumps(valor, ensure_ascii=False, sort_keys=True)


class Registro:
    def __init__(self, ruta):
        self.ruta = Path(ruta).resolve()
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self.conexion() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS hilos (
                    hilo TEXT PRIMARY KEY, analista TEXT NOT NULL, version TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS operaciones (
                    id TEXT PRIMARY KEY, interrupcion TEXT UNIQUE NOT NULL,
                    hilo TEXT NOT NULL, llamada TEXT NOT NULL, argumentos TEXT NOT NULL,
                    decision TEXT, estado TEXT NOT NULL DEFAULT 'pendiente',
                    registrado TEXT, UNIQUE(hilo, llamada));
                CREATE TABLE IF NOT EXISTS solicitudes (
                    id TEXT PRIMARY KEY, hilo TEXT NOT NULL, firma TEXT NOT NULL,
                    respuesta TEXT, creado TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS opiniones (
                    respuesta_id TEXT PRIMARY KEY, hilo TEXT NOT NULL,
                    le_sirvio INTEGER NOT NULL, comentario TEXT NOT NULL, fecha TEXT NOT NULL);
            ''')

    @contextmanager
    def conexion(self):
        db = sqlite3.connect(self.ruta, timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def bloqueo(self, hilo):
        with GUARDIA:
            return BLOQUEOS.setdefault((str(self.ruta), hilo), threading.RLock())

    def vincular(self, hilo, analista, version):
        if not hilo or len(hilo) > 100 or not analista or len(analista) > 60:
            raise ValueError("Identificador no válido.")
        with self.conexion() as db:
            db.execute("INSERT OR IGNORE INTO hilos VALUES (?, ?, ?)", (hilo, analista, version))
            fila = db.execute("SELECT * FROM hilos WHERE hilo=?", (hilo,)).fetchone()
            if fila["analista"] != analista or fila["version"] != version:
                raise ValueError("El hilo pertenece a otro perfil o versión.")

    def pendiente(self, hilo, interrupcion, llamada, argumentos):
        identificador = hashlib.sha256(f"{hilo}|{llamada}".encode()).hexdigest()
        with self.conexion() as db:
            db.execute("INSERT OR IGNORE INTO operaciones(id,interrupcion,hilo,llamada,argumentos) VALUES (?,?,?,?,?)",
                       (identificador, interrupcion, hilo, llamada, serializar(argumentos)))
            fila = db.execute("SELECT * FROM operaciones WHERE id=?", (identificador,)).fetchone()
            if fila["argumentos"] != serializar(argumentos) or fila["interrupcion"] != interrupcion:
                raise ValueError("La solicitud pendiente cambió; requiere una revisión nueva.")
        return dict(fila)

    def decidir(self, hilo, interrupcion, decision):
        if decision not in ("approve", "reject"):
            raise ValueError("La decisión debe ser approve o reject.")
        with self.conexion() as db:
            db.execute("BEGIN IMMEDIATE")
            fila = db.execute("SELECT * FROM operaciones WHERE interrupcion=? AND hilo=?", (interrupcion, hilo)).fetchone()
            if not fila:
                raise ValueError("La acción no pertenece al hilo o ya no existe.")
            if fila["decision"] and fila["decision"] != decision:
                raise ValueError("La acción ya recibió otra decisión.")
            if not fila["decision"]:
                db.execute("UPDATE operaciones SET decision=?, estado=? WHERE id=?",
                           (decision, "aprobado" if decision == "approve" else "rechazado", fila["id"]))
        return decision

    def registrar_aviso(self, hilo, llamada, argumentos):
        with self.conexion() as db:
            db.execute("BEGIN IMMEDIATE")
            fila = db.execute("SELECT * FROM operaciones WHERE hilo=? AND llamada=?", (hilo, llamada)).fetchone()
            if not fila or fila["decision"] != "approve" or fila["argumentos"] != serializar(argumentos):
                raise ValueError("Falta aprobación válida para este contenido.")
            if fila["estado"] != "registrado":
                ahora = datetime.now(ZoneInfo("America/Lima")).isoformat()
                db.execute("UPDATE operaciones SET estado='registrado', registrado=? WHERE id=?", (ahora, fila["id"]))
            return f"Aviso simulado registrado: {fila['id']}. No se envió correo real."

    def avisos(self):
        with self.conexion() as db:
            return [dict(f) for f in db.execute("SELECT * FROM operaciones WHERE estado='registrado'")]

    def estados(self, hilo, llamadas):
        with self.conexion() as db:
            filas = db.execute("SELECT id, llamada, decision, estado FROM operaciones WHERE hilo=?", (hilo,))
            return [dict(f) for f in filas if f["llamada"] in llamadas]

    def comprobar_hilo(self, hilo, analista, version):
        with self.conexion() as db:
            fila = db.execute("SELECT * FROM hilos WHERE hilo=?", (hilo,)).fetchone()
            if fila is None:
                raise KeyError("La conversación no existe.")
            if fila["analista"] != analista or fila["version"] != version:
                raise ValueError("El hilo pertenece a otro perfil o versión.")

    def iniciar_solicitud(self, identificador, hilo, contenido):
        firma = hashlib.sha256(serializar(contenido).encode()).hexdigest()
        with self.conexion() as db:
            db.execute("BEGIN IMMEDIATE")
            fila = db.execute("SELECT * FROM solicitudes WHERE id=?", (identificador,)).fetchone()
            if fila:
                if fila["hilo"] != hilo or fila["firma"] != firma:
                    raise ValueError("La solicitud ya se utilizó con otro contenido.")
                if fila["respuesta"] is None:
                    raise ValueError("La solicitud sigue sin confirmar; recupera el estado antes de reenviarla.")
                return json.loads(fila["respuesta"])
            ahora = datetime.now(ZoneInfo("America/Lima")).isoformat()
            db.execute("INSERT INTO solicitudes(id,hilo,firma,creado) VALUES (?,?,?,?)",
                       (identificador, hilo, firma, ahora))
        return None

    def finalizar_solicitud(self, identificador, respuesta):
        with self.conexion() as db:
            db.execute("UPDATE solicitudes SET respuesta=? WHERE id=?", (serializar(respuesta), identificador))

    def guardar_opinion(self, respuesta_id, hilo, le_sirvio, comentario):
        with self.conexion() as db:
            fila = db.execute("SELECT respuesta FROM solicitudes WHERE id=? AND hilo=?", (respuesta_id, hilo)).fetchone()
            if not fila or not fila[0] or json.loads(fila[0])["estado"] != "completado":
                raise ValueError("La opinión debe corresponder a una respuesta completa de esta conversación.")
            ahora = datetime.now(ZoneInfo("America/Lima")).isoformat()
            db.execute("INSERT OR REPLACE INTO opiniones VALUES (?,?,?,?,?)",
                       (respuesta_id, hilo, int(le_sirvio), comentario, ahora))

    def ultima_respuesta(self, hilo):
        with self.conexion() as db:
            fila = db.execute("SELECT respuesta FROM solicitudes WHERE hilo=? ORDER BY creado DESC LIMIT 1", (hilo,)).fetchone()
            return json.loads(fila[0]) if fila and fila[0] else None

