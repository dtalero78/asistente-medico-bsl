"""Mapa fijo Content SID de Twilio -> plantilla de Meta, para la linea 315 por Meta directo.

Lo usa services/whatsapp_meta.py solo cuando WHATSAPP_PROVIDER_315=meta. En produccion no se le
pregunta nada a Twilio: el nombre, el plan y el texto salen de aqui.

Copiado de BSL-PLATAFORMA2 (src/config/plantillas-meta.js, generado) para las cuatro plantillas
que manda esta app. Si una cambia alla, cambiarla aca.

plan['cuerpo'][i]  = la variable de Twilio ("1", "2"...) que va en el {{i+1}} del cuerpo de Meta.
plan['botones'][i] = la variable de Twilio del boton URL de indice i ([] si el boton es fijo).
cuerpo / botones   = texto de la plantilla en Meta (numeracion de Meta); solo para guardar en el
                     chat de IrisChat lo que le llego al paciente.
"""

PLANTILLAS_META = {
    # TWILIO_TEMPLATE_SUGERENCIAS_SALUD (services/ai.py)
    'HXfbada3ef5842e7ece844063edc6e2c81': {
        'nombre': 'sugerencias_salud_bsl_hxfbada3ef5842e7ece844063edc6e2c81',
        'idioma': 'es',
        'variable_entorno': 'TWILIO_TEMPLATE_SUGERENCIAS_SALUD',
        'cuerpo': ('✨ *Hola {{1}}* ✨\n\nGracias por completar tu entrevista de salud ocupacional con BSL.\n\n'
                   'Aqui tienes algunas recomendaciones personalizadas para ti:\n\n{{2}}\n\n'
                   '─────────────────\n🏥 *BSL - Salud Ocupacional*\nCuidamos de ti y tu bienestar laboral 💙'),
        'botones': [],
        'plan': {'cuerpo': ['1', '2'], 'botones': []},
    },
    # TWILIO_TEMPLATE_RESUMEN_ENTREVISTA (app.py, enviar_resumen_whatsapp)
    'HX9026ec77b747e611494ecd2280354059': {
        'nombre': 'resumen_entrevista_hx9026ec77b747e611494ecd2280354059',
        'idioma': 'es',
        'variable_entorno': 'TWILIO_TEMPLATE_RESUMEN_ENTREVISTA',
        'cuerpo': ('Hola {{1}}! 👋\n\n📋 Este es el resumen de tu entrevista médica con BSL:\n\n{{2}}\n\n'
                   '_BSL - Salud Ocupacional_ 🏥'),
        'botones': [],
        'plan': {'cuerpo': ['1', '2'], 'botones': []},
    },
    # TWILIO_TEMPLATE_CERTIFICADO_LISTO (services/ai.py)
    'HX2bdfa33cf1f2e36fe5f11bd6d735f848': {
        'nombre': 'certificado_listo_hx2bdfa33cf1f2e36fe5f11bd6d735f848',
        'idioma': 'es',
        'variable_entorno': 'TWILIO_TEMPLATE_CERTIFICADO_LISTO',
        'cuerpo': ('Hola {{1}}! 👋\n\nTu certificado médico ya está listo. Puedes descargarlo en el siguiente '
                   'enlace:\n\n{{2}}\n\n_Este enlace estará disponible por 30 días._'),
        'botones': [],
        'plan': {'cuerpo': ['1', '2'], 'botones': []},
    },
    # TWILIO_TEMPLATE_LINK_FORMULARIO (app.py, caso FORMULARIO_PENDIENTE). Twilio: {{1}} nombre,
    # {{2}} _id (va en el boton), {{3}} empresa (va en el {{2}} del cuerpo de Meta).
    'HXea23b4e56f1a6e1a0ebda2378355442e': {
        'nombre': 'link_formulario_utility_hxea23b4e56f1a6e1a0ebda2378355442e',
        'idioma': 'es',
        'variable_entorno': 'TWILIO_TEMPLATE_LINK_FORMULARIO',
        'cuerpo': ('Hola {{1}}! Te escribimos de BSL. \n\nPara continuar con tu proceso de consulta médica de '
                   'la empresa {{2}} debes haz clic en el botón y terminar las pruebas\n\n'
                   '¡Que tengas una excelente consulta!'),
        'botones': [{'texto': 'Conectarse', 'url': 'https://bsl-plataforma.com/?_id={{1}}'}],
        'plan': {'cuerpo': ['1', '3'], 'botones': [['2']]},
    },
}

# Lo que la app usa cuando la variable de entorno no esta puesta (hoy solo link_formulario).
SIDS_POR_DEFECTO = {
    'TWILIO_TEMPLATE_LINK_FORMULARIO': 'HXea23b4e56f1a6e1a0ebda2378355442e',
}
