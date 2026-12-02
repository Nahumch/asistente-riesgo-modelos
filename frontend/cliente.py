"""Cliente HTTP del frontend. No importa el agente ni las claves del proveedor."""

import requests


class ErrorAPI(Exception):
    def __init__(self, mensaje, no_confirmado=False, codigo=None):
        super().__init__(mensaje)
        self.no_confirmado = no_confirmado
        self.codigo = codigo


class ClienteAPI:
    def __init__(self, url, clave=""):
        self.url = url.rstrip("/")
        self.clave = clave

    def pedir(self, metodo, ruta, datos=None, parametros=None):
        try:
            respuesta = requests.request(metodo, self.url + ruta, json=datos, params=parametros,
                                        headers={"X-API-Key": self.clave},
                                        timeout=180 if metodo == "POST" else 20)
        except requests.RequestException:
            incierto = metodo == "POST" and ruta in ("/preguntar", "/decidir_aviso")
            mensaje = ("No se confirmó el resultado. Recupera el estado antes de enviar otra consulta."
                       if incierto else "No se pudo conectar con el servicio. Comprueba que esté iniciado.")
            raise ErrorAPI(mensaje, no_confirmado=incierto) from None
        if respuesta.status_code >= 400:
            if respuesta.status_code == 401:
                mensaje = "La aplicación no pudo autenticar el acceso. Revisa su configuración privada."
            elif respuesta.status_code >= 500:
                mensaje = "El servicio no está preparado o no pudo completar el pedido. Recupera el estado antes de reintentar."
            else:
                try:
                    detalle = respuesta.json().get("detail")
                except ValueError:
                    detalle = None
                mensaje = detalle if isinstance(detalle, str) else "No se aceptó el pedido. Revisa los datos."
            incierto = respuesta.status_code >= 500 and metodo == "POST" and ruta in ("/preguntar", "/decidir_aviso")
            raise ErrorAPI(mensaje, no_confirmado=incierto, codigo=respuesta.status_code)
        try:
            datos = respuesta.json()
            if not isinstance(datos, dict):
                raise ValueError
            return datos
        except ValueError:
            raise ErrorAPI("El servicio devolvió una respuesta no reconocida.", no_confirmado=metodo == "POST") from None

