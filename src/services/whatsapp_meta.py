"""Envio por la API de Meta (WhatsApp Cloud API) de lo que sale por la linea 315.

Interruptor: WHATSAPP_PROVIDER_315 = twilio (default) | meta. Mismos nombres que BSL-PLATAFORMA2
(src/helpers/meta-lineas.js).
- Apagado (o cualquier valor que no sea "meta") todo sale por Twilio, exactamente como antes.
- Encendido, SOLO lo que sale desde la 315 (+57 315 336 9631) va a Meta. Otro remitente sigue
  por Twilio.
- Volver atras = WHATSAPP_PROVIDER_315=twilio en DigitalOcean, sin cambiar codigo.

Variables: META_WA_ACCESS_TOKEN, META_WA_LINEA_315_PHONE_ID (y META_WA_API_VERSION, opcional).

Las plantillas se siguen pidiendo por su Content SID de Twilio; el mapa fijo plantillas_meta.py
dice el nombre en Meta y que variable va en cada parametro. Un SID que no esta en el mapa, una
variable vacia o una credencial que falta NO caen a Twilio: devuelven success False con el motivo
y quedan en el log. Con el numero ya fuera de Twilio, Twilio no podria entregarlo.

Devuelve la misma forma que el envio por Twilio ({success, sid, status} o {success, error}); el
`sid` es el id de Meta ("wamid...."), que se guarda en mensajes_whatsapp.sid_twilio igual que lo
hace PLATAFORMA2.
"""
import logging
import os
import re
import time

import requests
from urllib3.exceptions import NewConnectionError

from services.phone import es_bsuid
from services.plantillas_meta import PLANTILLAS_META, SIDS_POR_DEFECTO

logger = logging.getLogger(__name__)

NUMERO_315 = '573153369631'
API_VERSION_DEFAULT = 'v21.0'
TIMEOUT_S = 15
MAX_INTENTOS = 3


class EnvioMetaError(Exception):
    """Algo impide armar o mandar el mensaje: se devuelve el motivo en vez de mandar algo roto."""


def _solo_digitos(valor):
    return re.sub(r'\D', '', str(valor or ''))


def es_linea_315(remitente):
    """'whatsapp:+573153369631', '+573153369631' o solo digitos."""
    return _solo_digitos(remitente) == NUMERO_315


def meta_encendido(env=None):
    env = os.environ if env is None else env
    return (env.get('WHATSAPP_PROVIDER_315') or '').strip().lower() == 'meta'


def proveedor_para_envio(remitente, env=None):
    """'meta' solo si el remitente es la 315 Y el interruptor dice meta; si no, 'twilio'."""
    return 'meta' if meta_encendido(env) and es_linea_315(remitente) else 'twilio'


def config_meta(env=None):
    env = os.environ if env is None else env
    phone_id = (env.get('META_WA_LINEA_315_PHONE_ID') or '').strip()
    token = (env.get('META_WA_ACCESS_TOKEN') or '').strip()
    faltan = [n for n, v in (('META_WA_LINEA_315_PHONE_ID', phone_id), ('META_WA_ACCESS_TOKEN', token)) if not v]
    if faltan:
        raise EnvioMetaError('META_NO_CONFIGURADO: falta ' + ', '.join(faltan))
    version = (env.get('META_WA_API_VERSION') or '').strip() or API_VERSION_DEFAULT
    return phone_id, token, version


def telefono_para_meta(celular_bd):
    """'+573001234567' (lo que da normalizar_telefono) -> '573001234567'."""
    # Un BSUID (usuario que oculto su numero) no es un telefono: como en PLATAFORMA2, no se adivina
    # como lo recibe Meta.
    if es_bsuid(celular_bd):
        raise EnvioMetaError(f'META_DESTINO_BSUID: {celular_bd} no es un telefono')
    digitos = _solo_digitos(celular_bd)
    if not digitos:
        raise EnvioMetaError(f'Numero de WhatsApp invalido: {celular_bd!r}')
    return digitos


def plantilla_meta(content_sid, plantillas=None):
    plantillas = PLANTILLAS_META if plantillas is None else plantillas
    p = plantillas.get(content_sid)
    if not p:
        raise EnvioMetaError(f'META_PLANTILLA_SIN_MAPEO: la plantilla {content_sid} no esta en '
                             'services/plantillas_meta.py')
    return p


def _valor(plantilla, variables, n):
    v = variables.get(n)
    # Meta rechaza un parametro vacio: mejor decir cual falta que mandar y que rebote.
    if v is None or str(v).strip() == '':
        raise EnvioMetaError(f"META_PLANTILLA_INCOMPLETA: a {plantilla['nombre']} le falta la variable "
                             f"{{{{{n}}}}} (o llego vacia)")
    return str(v)


def payload_plantilla(celular_bd, plantilla, variables):
    """Cuerpo de POST /{phone_id}/messages. `variables` como las manda Twilio ({"1": ..})."""
    components = []
    cuerpo = plantilla['plan'].get('cuerpo') or []
    if cuerpo:
        components.append({'type': 'body',
                           'parameters': [{'type': 'text', 'text': _valor(plantilla, variables, n)}
                                          for n in cuerpo]})
    for index, vars_boton in enumerate(plantilla['plan'].get('botones') or []):
        if not vars_boton:
            continue
        # Solo la parte variable (el sufijo que va en el {{1}} de la URL de la plantilla).
        components.append({'type': 'button', 'sub_type': 'url', 'index': str(index),
                           'parameters': [{'type': 'text', 'text': _valor(plantilla, variables, vars_boton[0])}]})
    template = {'name': plantilla['nombre'], 'language': {'code': plantilla['idioma']}}
    if components:
        template['components'] = components
    return {'messaging_product': 'whatsapp', 'to': telefono_para_meta(celular_bd),
            'type': 'template', 'template': template}


def payload_texto(celular_bd, texto):
    """Texto libre: solo entrega dentro de la ventana de 24 h, igual que en Twilio."""
    return {'messaging_product': 'whatsapp', 'to': telefono_para_meta(celular_bd),
            'type': 'text', 'text': {'body': texto}}


def texto_plantilla(plantilla, variables):
    """Lo que le llego al paciente, para guardarlo en el chat (mismo formato que con Twilio:
    cuerpo con las variables y una linea "🔗 url" por boton)."""
    cuerpo = plantilla['plan'].get('cuerpo') or []

    def poner(texto, numeros):
        return re.sub(r'\{\{(\d+)\}\}',
                      lambda m: str(variables.get(numeros[int(m.group(1)) - 1], m.group(0)))
                      if 0 < int(m.group(1)) <= len(numeros) else m.group(0), texto or '')

    texto = poner(plantilla['cuerpo'], cuerpo)
    botones = plantilla['plan'].get('botones') or []
    urls = [poner(b['url'], botones[i] if i < len(botones) else [])
            for i, b in enumerate(plantilla.get('botones') or []) if b.get('url')]
    if urls:
        texto += '\n' + '\n'.join(f'🔗 {u}' for u in urls)
    return texto


def es_reintentable(status, codigo_meta):
    """429/5xx y limites o caidas de Meta (4, 80007, 130429, 131016). No los errores de datos."""
    if status is None:
        return False
    if status == 429 or status >= 500:
        return True
    return codigo_meta in (4, 80007, 130429, 131016)


def _sin_envio(e):
    """Error de red en el que es seguro que el pedido nunca llego a Meta (no resolvio el nombre o
    no pudo conectar). Un corte a mitad de camino pudo dejar el mensaje aceptado: no se repite."""
    if isinstance(e, requests.exceptions.ConnectTimeout):
        return True
    if isinstance(e, requests.exceptions.ConnectionError):
        razon = getattr(e.args[0], 'reason', None) if e.args else None
        return isinstance(razon, NewConnectionError)
    return False


def enviar(payload, env=None, post=None, esperar=time.sleep):
    """POST a Meta con reintento corto. Devuelve {success, sid, status} o {success: False, error}.
    Sin respaldo por Twilio."""
    post = post or requests.post
    try:
        phone_id, token, version = config_meta(env)
    except EnvioMetaError as e:
        logger.error('[Meta WA] WHATSAPP_PROVIDER_315=meta pero %s. No se manda por Twilio.', e)
        return {'success': False, 'error': str(e)}
    url = f'https://graph.facebook.com/{version}/{phone_id}/messages'
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}

    intento = 1
    while True:
        status, codigo, reintentable = None, None, False
        try:
            res = post(url, json=payload, headers=headers, timeout=TIMEOUT_S)
            status = res.status_code
            try:
                data = res.json() or {}
            except ValueError:
                data = {}
            if 200 <= status < 300:
                wamid = ((data.get('messages') or [{}])[0] or {}).get('id')
                if not wamid:
                    logger.warning('[Meta WA] Meta acepto el mensaje (HTTP %s) pero no devolvio id', status)
                logger.info('[Meta WA] Enviado - id: %s', wamid)
                return {'success': True, 'sid': wamid, 'status': 'accepted'}
            err = data.get('error') or {}
            codigo = err.get('code') if isinstance(err.get('code'), int) else None
            detalle = (err.get('error_data') or {}).get('details') or err.get('message') or f'HTTP {status}'
            error = f'Error {codigo if codigo is not None else status}: {detalle}'
            reintentable = es_reintentable(status, codigo)
        except requests.exceptions.ConnectTimeout as e:
            error = f'No se pudo conectar con Meta: {e}'
            reintentable = True
        except requests.exceptions.Timeout:
            # Un timeout no dice si Meta lo acepto: no se repite, para no duplicar el WhatsApp.
            error = 'Timeout - Meta tardo demasiado'
            logger.error('[Meta WA] %s', error)
            return {'success': False, 'error': error}
        except requests.exceptions.RequestException as e:
            error = f'Error de red con Meta: {e}'
            reintentable = _sin_envio(e)

        if reintentable and intento < MAX_INTENTOS:
            espera = 2 ** intento
            logger.warning('[Meta WA] Intento %s fallo (%s), reintentando en %ss', intento, error, espera)
            esperar(espera)
            intento += 1
            continue
        logger.error('[Meta WA] Error tras %s intento(s): %s', intento, error)
        return {'success': False, 'error': error}


def sids_sin_mapeo(env=None, plantillas=None):
    """SIDs que la app usaria (variable de entorno o defecto) y no estan en el mapa: con Meta
    encendido cada uno haria fallar su envio. Se avisa al arrancar."""
    env = os.environ if env is None else env
    plantillas = PLANTILLAS_META if plantillas is None else plantillas
    variables = set(SIDS_POR_DEFECTO) | {p['variable_entorno'] for p in plantillas.values()}
    faltan = []
    for v in sorted(variables):
        sid = (env.get(v) or SIDS_POR_DEFECTO.get(v) or '').strip()
        if sid and sid not in plantillas:
            faltan.append((v, sid))
    return faltan
