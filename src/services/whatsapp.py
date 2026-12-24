import os
import re
import json
import logging
from twilio.rest import Client
from db import db_pool
from services.phone import normalizar_telefono, formatear_para_whatsapp
from services import whatsapp_meta

logger = logging.getLogger(__name__)

twilio_client = Client(
    os.getenv('TWILIO_ACCOUNT_SID'),
    os.getenv('TWILIO_AUTH_TOKEN')
)

# Esta app solo atiende pacientes de BSL. Las tablas de WhatsApp son multi-tenant
# (las comparte con BSL-PLATAFORMA2), asi que todo lo que se lee o escribe va
# filtrado por tenant: si no, un celular que tambien existe en otro tenant podria
# recibir el mensaje en esa conversacion y no verse en ninguna bandeja de IrisChat.
TENANT_ID = 'bsl'

# Texto de las plantillas Twilio Content (son inmutables -> 1 fetch por SID).
_plantillas_cache = {}


def _aplicar_variables(texto, variables):
    return re.sub(r'\{\{(\d+)\}\}', lambda m: str(variables.get(m.group(1), m.group(0))), texto or '')


def _texto_plantilla(content_sid, variables):
    """Texto legible de la plantilla para guardarlo en el chat.

    Mismo criterio que BSL-PLATAFORMA2 (renderTemplateMensaje): el body con las
    variables sustituidas mas los links de los botones. Asi IrisChat muestra lo que
    el paciente recibio. Antes se guardaba '[TEMPLATE] HX... | {{1}}: ...', un formato
    que IrisChat no sabe leer y que dibujaba como una tarjeta vacia.
    """
    if content_sid not in _plantillas_cache:
        try:
            types = twilio_client.content.v1.contents(content_sid).fetch().types or {}
            body, actions = '', []
            for t in types.values():
                # twilio/text usa `body`; twilio/card pone el texto en `title`.
                if not body and (t.get('body') or t.get('title')):
                    body = t.get('body') or t.get('title')
                if not actions and isinstance(t.get('actions'), list):
                    actions = t['actions']
            if body:
                _plantillas_cache[content_sid] = (body, actions)
        except Exception as e:
            logger.warning("No se pudo leer el texto de la plantilla %s: %s", content_sid, e)

    if content_sid in _plantillas_cache:
        body, actions = _plantillas_cache[content_sid]
        texto = _aplicar_variables(body, variables)
        urls = [a for a in actions if a and a.get('type') == 'URL' and a.get('url')]
        if urls:
            texto += '\n' + '\n'.join(f"🔗 {_aplicar_variables(a['url'], variables)}" for a in urls)
        return texto

    # Si Twilio no responde: el placeholder de PLATAFORMA2, que IrisChat si sabe dibujar.
    vars_texto = ', '.join(f'{{{{{k}}}}}: {v}' for k, v in variables.items())
    return f'[TEMPLATE] Template enviado ({content_sid})\nVariables: {vars_texto}'


def _destino(to):
    """('whatsapp:+57...' para Twilio, '+57...' para conversaciones_whatsapp).

    Con el mismo helper que PLATAFORMA2, para que el celular guardado coincida con el
    de la conversacion que ya existe y no se cree otra para el mismo paciente.
    """
    celular_bd = normalizar_telefono(to)
    if not celular_bd:
        raise ValueError(f"Numero de WhatsApp invalido: {to!r}")
    return formatear_para_whatsapp(celular_bd), celular_bd


def send_template_message(to, content_sid, variables: dict):
    """Envia mensaje de WhatsApp usando una plantilla Twilio aprobada por Meta."""
    try:
        to_whatsapp, celular_bd = _destino(to)
        from_whatsapp = os.getenv('TWILIO_WHATSAPP_FROM')

        if whatsapp_meta.proveedor_para_envio(from_whatsapp) == 'meta':
            return _plantilla_por_meta(celular_bd, content_sid, variables)

        message_response = twilio_client.messages.create(
            content_sid=content_sid,
            content_variables=json.dumps(variables),
            from_=from_whatsapp,
            to=to_whatsapp
        )

        logger.info("Template enviado - SID: %s, Estado: %s", message_response.sid, message_response.status)

        contenido = _texto_plantilla(content_sid, variables)
        _registrar_mensaje_bd(celular_bd, contenido, message_response.sid, tipo_mensaje='template')

        return {"success": True, "sid": message_response.sid, "status": message_response.status}

    except Exception as e:
        logger.error("Error al enviar template WhatsApp: %s", e)
        return {"success": False, "error": str(e)}


def send_text_message(to, message):
    """Envia mensaje de WhatsApp usando Twilio y registra en BD."""
    try:
        to_whatsapp, celular_bd = _destino(to)
        from_whatsapp = os.getenv('TWILIO_WHATSAPP_FROM')

        if whatsapp_meta.proveedor_para_envio(from_whatsapp) == 'meta':
            return _texto_por_meta(celular_bd, message)

        logger.info("Enviando WhatsApp de %s a %s", from_whatsapp, to_whatsapp)

        message_response = twilio_client.messages.create(
            body=message,
            from_=from_whatsapp,
            to=to_whatsapp
        )

        logger.info("WhatsApp enviado - SID: %s, Estado: %s", message_response.sid, message_response.status)

        conversacion_id = _registrar_mensaje_bd(celular_bd, message, message_response.sid)

        return {
            "success": True,
            "sid": message_response.sid,
            "status": message_response.status,
            "conversacion_id": conversacion_id
        }

    except Exception as e:
        logger.error("Error al enviar por WhatsApp (Twilio): %s", e)
        return {
            "success": False,
            "error": str(e)
        }


# --- Linea 315 por Meta directo (WHATSAPP_PROVIDER_315=meta). Ver services/whatsapp_meta.py ---
# Mismo registro en conversaciones_whatsapp / mensajes_whatsapp que con Twilio; el id de Meta
# (wamid) va en sid_twilio, como en PLATAFORMA2. Sin respaldo por Twilio.

def _plantilla_por_meta(celular_bd, content_sid, variables):
    try:
        plantilla = whatsapp_meta.plantilla_meta(content_sid)
        payload = whatsapp_meta.payload_plantilla(celular_bd, plantilla, variables)
    except whatsapp_meta.EnvioMetaError as e:
        logger.error("[Meta WA] No se manda la plantilla %s: %s", content_sid, e)
        return {"success": False, "error": str(e)}
    logger.info("[Meta WA] Enviando plantilla %s (%s) a %s", plantilla['nombre'], content_sid, payload['to'])
    resultado = whatsapp_meta.enviar(payload)
    if resultado.get('success') and resultado.get('sid'):
        _registrar_mensaje_bd(celular_bd, whatsapp_meta.texto_plantilla(plantilla, variables),
                              resultado['sid'], tipo_mensaje='template')
    return resultado


def _texto_por_meta(celular_bd, message):
    try:
        payload = whatsapp_meta.payload_texto(celular_bd, message)
    except whatsapp_meta.EnvioMetaError as e:
        logger.error("[Meta WA] No se manda el texto: %s", e)
        return {"success": False, "error": str(e)}
    logger.info("[Meta WA] Enviando texto a %s", payload['to'])
    resultado = whatsapp_meta.enviar(payload)
    if resultado.get('success') and resultado.get('sid'):
        resultado['conversacion_id'] = _registrar_mensaje_bd(celular_bd, message, resultado['sid'])
    return resultado


if whatsapp_meta.meta_encendido():
    for _variable, _sid in whatsapp_meta.sids_sin_mapeo():
        logger.error("[Meta WA] %s=%s no esta en services/plantillas_meta.py: ese envio fallara por la 315",
                     _variable, _sid)


def _registrar_mensaje_bd(celular, contenido, sid_twilio, tipo_mensaje='text'):
    """Registra o actualiza la conversacion y guarda el mensaje en BD."""
    conversacion_id = None
    try:
        with db_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'SELECT id FROM conversaciones_whatsapp WHERE celular = %s AND tenant_id = %s',
                    (celular, TENANT_ID)
                )
                conv_existente = cur.fetchone()

                # El bot de la 315 queda como esté (Daniel, 10-dic-2026: al agendar el bot queda
                # activo; antes cada mensaje del asistente lo apagaba y el paciente se quedaba sin
                # respuesta). Lo apaga un asesor en IrisChat, no este registro.
                if conv_existente:
                    conversacion_id = conv_existente[0]
                    cur.execute(
                        '''UPDATE conversaciones_whatsapp
                           SET fecha_ultima_actividad = NOW()
                           WHERE id = %s AND tenant_id = %s''',
                        (conversacion_id, TENANT_ID)
                    )
                    logger.info("Conversacion actualizada para %s - Conv ID: %s", celular, conversacion_id)
                else:
                    cur.execute(
                        '''INSERT INTO conversaciones_whatsapp
                           (celular, nombre_paciente, estado, "stopBot", bot_activo, fecha_ultima_actividad, tenant_id)
                           VALUES (%s, %s, 'cerrada', false, true, NOW(), %s)
                           RETURNING id''',
                        (celular, 'Asistente Medico IA', TENANT_ID)
                    )
                    conversacion_id = cur.fetchone()[0]
                    logger.info("Nueva conversacion creada para %s - Conv ID: %s", celular, conversacion_id)

                cur.execute(
                    'SELECT id FROM mensajes_whatsapp WHERE sid_twilio = %s AND tenant_id = %s',
                    (sid_twilio, TENANT_ID)
                )
                mensaje_existente = cur.fetchone()

                if not mensaje_existente:
                    cur.execute(
                        '''INSERT INTO mensajes_whatsapp
                           (conversacion_id, contenido, direccion, sid_twilio, tipo_mensaje,
                            enviado_por_tipo, timestamp, tenant_id)
                           VALUES (%s, %s, 'saliente', %s, %s, 'sistema', NOW(), %s)
                           RETURNING id''',
                        (conversacion_id, contenido, sid_twilio, tipo_mensaje, TENANT_ID)
                    )
                    mensaje_id = cur.fetchone()[0]
                    # IrisChat solo pinta mensajes nuevos cuando le llega un evento de socket,
                    # y esta app no tiene socket. PLATAFORMA2 hace LISTEN de este canal y emite
                    # el evento (src/services/whatsapp-externo-listener.js). Postgres lo entrega
                    # recien con el commit, asi que nunca avisa de un mensaje que no quedo guardado.
                    cur.execute(
                        "SELECT pg_notify('whatsapp_mensaje_externo', %s)",
                        (json.dumps({'mensaje_id': mensaje_id}),)
                    )
                    logger.info("Mensaje guardado en mensajes_whatsapp - Conv ID: %s, SID: %s", conversacion_id, sid_twilio)
                else:
                    logger.info("Mensaje %s ya existe en BD, omitiendo duplicado", sid_twilio)

                conn.commit()

    except Exception as db_error:
        logger.warning("Error al registrar conversacion/mensaje en BD: %s", db_error)

    return conversacion_id
