"""Renderizado y acciones Streamlit con un servicio HTTP simulado."""

import copy
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import requests
from streamlit.testing.v1 import AppTest


class RespuestaHTTP:
    def __init__(self, datos, status=200):
        self.datos, self.status_code = datos, status

    def json(self):
        return copy.deepcopy(self.datos)


class Interfaz(unittest.TestCase):
    def setUp(self):
        self.pedidos = []
        self.aprobacion = False
        self.timeout = False
        self.varios = False
        self.app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=15)
        self.mock = patch("requests.request", side_effect=self.http)
        self.mock.start()

    def tearDown(self):
        self.mock.stop()

    def http(self, metodo, url, json=None, **kwargs):
        if url.endswith("/salud"):
            return RespuestaHTTP({"estado": "ok"})
        self.pedidos.append((metodo, url.rsplit("/", 1)[-1], copy.deepcopy(json)))
        if self.timeout and url.endswith("/preguntar"):
            raise requests.Timeout()
        if url.endswith("/feedback"):
            return RespuestaHTTP({"guardado": True, "destino": "local"})
        datos = {"estado": "completado", "respuesta": "Respuesta de prueba.", "hilo_id": str(uuid4()),
                 "respuesta_id": str(uuid4()), "pendientes": [], "acciones": [],
                 "herramientas": [], "fuentes": []}
        if url.endswith("/preguntar") and self.aprobacion:
            datos.update(estado="pendiente_aprobacion", respuesta="", pendientes=[{
                "id": "pausa-prueba", "herramienta": "enviar_aviso",
                "argumentos": {"destinatario": "area@entidad.example", "asunto": "Aviso de prueba",
                               "cuerpo": "Contenido exacto para aprobar."}}])
        elif url.endswith("/preguntar"):
            datos["fuentes"] = [{"fuente": "documento-prueba.pdf", "pagina": 1, "texto": "Pasaje sintético.", "puntaje": 0.9}]
        elif url.endswith("/conversacion"):
            datos["fuentes"] = [{"fuente": "documento-prueba.pdf", "pagina": 1, "texto": "Pasaje sintético."}]
            datos["historial"] = [{"rol": "user", "texto": "Consulta anterior."},
                                  {"rol": "assistant", "texto": datos["respuesta"]}]
        elif url.endswith("/decidir_aviso"):
            datos["acciones"] = [{"id": "registro-prueba", "estado": "registrado" if json["decision"] == "approve" else "rechazado"}]
        if self.varios and url.endswith("/preguntar"):
            otra = copy.deepcopy(datos["pendientes"][0])
            otra["id"] = "otra-pausa"
            datos["pendientes"].append(otra)
        elif self.varios and url.endswith("/decidir_aviso"):
            self.varios = False
            datos.update(estado="pendiente_aprobacion", respuesta="", pendientes=[{
                "id": "otra-pausa", "herramienta": "enviar_aviso", "argumentos": {
                    "destinatario": "area@entidad.example", "asunto": "Segundo aviso", "cuerpo": "Otro contenido."}}])
        return RespuestaHTTP(datos)

    def test_inicio_respuesta_fuentes_y_opinion(self):
        self.app.run()
        self.assertEqual(len(self.app.exception), 0)
        self.assertEqual(len(self.pedidos), 0)
        self.app.chat_input[0].set_value("Consulta de ejemplo.").run()
        self.assertEqual(len(self.app.exception), 0)
        self.assertEqual(len(self.app.chat_message), 2)
        self.assertTrue(any(e.label == "Revisar fuentes" for e in self.app.expander))
        self.app.radio[0].set_value("Sí")
        boton = next(b for b in self.app.button if b.label == "Guardar opinión")
        boton.click().run()
        self.assertEqual(self.pedidos[-1][1], "feedback")
        self.assertTrue(self.pedidos[-1][2]["le_sirvio"])

    def test_avisos_aprobar_y_rechazar(self):
        for etiqueta, decision in (("Aprobar aviso", "approve"), ("Rechazar aviso", "reject")):
            with self.subTest(decision=decision):
                self.app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=15)
                self.aprobacion = True
                self.app.run()
                self.app.chat_input[0].set_value("Prepara el aviso.").run()
                self.assertEqual(len(self.app.exception), 0)
                self.assertTrue(self.app.chat_input[0].disabled)
                self.assertTrue(any(t.value == "Contenido exacto para aprobar." and t.disabled for t in self.app.text_area))
                next(b for b in self.app.button if b.label == etiqueta).click().run()
                self.assertEqual(len(self.app.exception), 0)
                self.assertEqual(self.pedidos[-1][1], "decidir_aviso")
                self.assertEqual(self.pedidos[-1][2]["decision"], decision)
                self.assertNotIn("argumentos", self.pedidos[-1][2])
                self.assertFalse(self.app.chat_input[0].disabled)

    def test_timeout_no_reenvia_automaticamente(self):
        self.timeout = True
        self.app.run()
        self.app.chat_input[0].set_value("Consulta de prueba.").run()
        self.assertEqual(len(self.app.exception), 0)
        self.assertTrue(self.app.chat_input[0].disabled)
        self.app.run()
        self.assertEqual(sum(p[1] == "preguntar" for p in self.pedidos), 1)
        self.assertTrue(any(b.label == "Recuperar estado" and not b.disabled for b in self.app.button))

    def test_varios_avisos_se_deciden_independientemente(self):
        self.aprobacion = True
        self.varios = True
        self.app.run()
        self.app.chat_input[0].set_value("Prepara los avisos.").run()
        self.assertEqual(sum(b.label == "Aprobar aviso" for b in self.app.button), 2)
        next(b for b in self.app.button if b.label == "Aprobar aviso").click().run()
        self.assertEqual(len(self.app.exception), 0)
        self.assertEqual(sum(b.label == "Aprobar aviso" for b in self.app.button), 1)
        self.assertTrue(self.app.chat_input[0].disabled)
        self.assertTrue(any("Aviso simulado registrado" in e.value for e in self.app.success))
        next(b for b in self.app.button if b.label == "Rechazar aviso").click().run()
        self.assertFalse(self.app.chat_input[0].disabled)

    def test_cambio_de_perfil_limpia_conversacion(self):
        self.app.run()
        self.app.chat_input[0].set_value("Consulta de prueba.").run()
        anterior = self.app.session_state["hilo_id"]
        self.app.selectbox[0].set_value("jorge").run()
        self.assertEqual(len(self.app.exception), 0)
        self.assertNotEqual(self.app.session_state["hilo_id"], anterior)
        self.assertEqual(len(self.app.chat_message), 0)

    def test_recupera_historial_fuentes_y_formulario(self):
        self.app.run()
        next(b for b in self.app.button if b.label == "Recuperar estado").click().run()
        self.assertEqual(len(self.app.exception), 0)
        self.assertEqual(len(self.app.chat_message), 2)
        self.assertTrue(any(e.label == "Revisar fuentes" for e in self.app.expander))
        self.assertEqual(len(self.app.radio), 1)


if __name__ == "__main__":
    unittest.main()

