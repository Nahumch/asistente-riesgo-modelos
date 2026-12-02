"""Controles del índice publicable, URL de destino y métricas sin doble conteo."""

import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from asistente.configuracion import BACKEND
from asistente.metricas import resumir
from asistente.utils.documentos import conectar_indice
from preparar_indice_despliegue import restaurar, verificar
from paso8_verificar_despliegue import validar_url


def nodo(identificador, segundos=1, **cambios):
    inicio = datetime(2026, 12, 1, tzinfo=timezone.utc)
    datos = dict(id=identificador, start_time=inicio, end_time=inicio + timedelta(seconds=segundos),
                 metadata={}, extra={}, outputs={"estado": "completado"}, error=None,
                 feedback_stats={}, run_type="chain", name="consulta-riesgo-modelos",
                 prompt_tokens=None, completion_tokens=None, total_cost=None)
    return SimpleNamespace(**{**datos, **cambios})


class Metricas(unittest.TestCase):
    def test_reanudacion_una_consulta_y_latencia_activa_sin_espera(self):
        pausa = nodo("pausa", 2, metadata={"consulta_id": "consulta-a"}, outputs={"estado": "pendiente_aprobacion"})
        reanudar = nodo("reanudar", 3, metadata={"consulta_id": "consulta-a"},
                        start_time=pausa.start_time + timedelta(hours=1),
                        end_time=pausa.start_time + timedelta(hours=1, seconds=3))
        otra = nodo("otra", 10, metadata={"consulta_id": "consulta-b"})
        resumen = resumir([pausa, reanudar, otra], [])
        self.assertEqual(resumen["consultas_logicas_en_ventana"], 2)
        self.assertEqual(resumen["invocaciones"], 3)
        self.assertEqual(resumen["latencia_activa_p50_s"], 5)
        self.assertEqual(resumen["latencia_activa_p95_s"], 10)

    def test_tokens_unicos_solo_modelos_y_costo_desconocido(self):
        raiz = nodo("raiz", prompt_tokens=9999, completion_tokens=9999)
        modelo = nodo("llm", run_type="LLM", prompt_tokens=10, completion_tokens=20)
        resumen = resumir([raiz], [raiz, modelo, modelo])
        self.assertEqual(resumen["tokens_por_consulta_en_ventana"], 30)
        self.assertEqual(resumen["llamadas_modelo"], 1)
        self.assertIsNone(resumen["costo_reportado_usd"])

    def test_fallo_devuelto_como_texto_no_desaparece(self):
        raiz = nodo("raiz")
        tool = nodo("tool", run_type="tool", name="consultar_feriados",
                    outputs={"output": "No pude consultar los feriados. No se calculó una cifra."})
        resumen = resumir([raiz], [tool])
        self.assertEqual(resumen["con_error_final"], 0)
        self.assertEqual(len(resumen["incidencias_tools"]), 1)

    def test_sin_datos_no_simula_latencia_costo_ni_feedback(self):
        resumen = resumir([], [])
        self.assertEqual(resumen["consultas_logicas_en_ventana"], 0)
        for campo in ("latencia_activa_p50_s", "tasa_error_final", "costo_reportado_usd", "utilidad_media"):
            self.assertIsNone(resumen[campo])


class SQLiteVectorial(unittest.TestCase):
    def test_python_sin_extensiones_usa_controlador_con_vectores(self):
        import sqlite_vec

        sin_extensiones = SimpleNamespace(Connection=object)
        paquete_alternativo = SimpleNamespace(dbapi2=sqlite3)
        with patch("asistente.utils.documentos.sqlite3", sin_extensiones), \
                patch.dict(sys.modules, {"pysqlite3": paquete_alternativo}):
            conexion = conectar_indice(":memory:")
        try:
            conexion.enable_load_extension(True)
            sqlite_vec.load(conexion)
            conexion.enable_load_extension(False)
            distancia = conexion.execute("SELECT vec_distance_cosine('[1,0]', '[1,0]')").fetchone()[0]
            self.assertAlmostEqual(distancia, 0)
        finally:
            conexion.close()


class Publicacion(unittest.TestCase):
    def setUp(self):
        self.base = BACKEND / ".pruebas_temporales"
        self.base.mkdir(exist_ok=True)
        self.temporal = tempfile.TemporaryDirectory(dir=self.base)
        self.ruta = Path(self.temporal.name)

    def tearDown(self):
        assert self.ruta.resolve().is_relative_to(self.base.resolve())
        self.temporal.cleanup()

    def test_indice_con_tablas_de_usuario_se_rechaza(self):
        ruta = self.ruta / "indice.db"
        fuente = sqlite3.connect((BACKEND / "documentos.db").as_uri() + "?mode=ro", uri=True)
        destino = sqlite3.connect(ruta)
        try:
            fuente.backup(destino)
            destino.execute("CREATE TABLE opiniones (texto TEXT)")
            destino.commit()
        finally:
            fuente.close()
            destino.close()
        with self.assertRaisesRegex(ValueError, "tablas ajenas"):
            verificar(ruta)

    def test_paquete_alterado_no_crea_base(self):
        archivo = self.ruta / "indice.zip"
        from asistente.utils.documentos import huella
        with zipfile.ZipFile(archivo, "w") as zip:
            zip.writestr("manifiesto.json", json.dumps({"huella": huella(), "sha256": "no-coincide"}))
            zip.writestr("documentos.db", b"contenido-alterado")
        with patch("preparar_indice_despliegue.ARCHIVO", archivo), patch("preparar_indice_despliegue.BACKEND", self.ruta):
            with self.assertRaisesRegex(ValueError, "integridad"):
                restaurar()
        self.assertFalse((self.ruta / "documentos.db").exists())

    def test_url_impide_enviar_clave_a_otro_dominio_o_redireccion(self):
        self.assertEqual(validar_url("https://mi-servicio.onrender.com/"), "https://mi-servicio.onrender.com")
        for url in ["http://mi-servicio.onrender.com", "https://onrender.com.ejemplo.net", "https://ejemplo.net",
                    "https://usuario@mi-servicio.onrender.com", "https://mi-servicio.onrender.com?destino=otro"]:
            with self.assertRaises(ValueError, msg=url):
                validar_url(url)


if __name__ == "__main__":
    unittest.main()
