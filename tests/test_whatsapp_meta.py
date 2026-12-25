"""Linea 315 por Meta directo (WHATSAPP_PROVIDER_315=meta). Sin red ni token real.

    python -m unittest tests.test_whatsapp_meta
"""
import os
import sys
import unittest
from unittest import mock

import requests
from urllib3.exceptions import NewConnectionError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services import whatsapp, whatsapp_meta as wm  # noqa: E402
from services.plantillas_meta import PLANTILLAS_META  # noqa: E402

FROM_315 = 'whatsapp:+573153369631'
ENV_META = {'WHATSAPP_PROVIDER_315': 'meta', 'META_WA_ACCESS_TOKEN': 'tok-prueba',
            'META_WA_LINEA_315_PHONE_ID': '111222333', 'TWILIO_WHATSAPP_FROM': FROM_315}


class _Res:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


class Interruptor(unittest.TestCase):
    def test_twilio_por_defecto(self):
        self.assertEqual(wm.proveedor_para_envio(FROM_315, {}), 'twilio')
        self.assertEqual(wm.proveedor_para_envio(FROM_315, {'WHATSAPP_PROVIDER_315': 'twilio'}), 'twilio')
        self.assertEqual(wm.proveedor_para_envio(FROM_315, {'WHATSAPP_PROVIDER_315': 'metaa'}), 'twilio')

    def test_meta_solo_para_la_315(self):
        env = {'WHATSAPP_PROVIDER_315': ' META '}
        self.assertEqual(wm.proveedor_para_envio(FROM_315, env), 'meta')
        self.assertEqual(wm.proveedor_para_envio('+573153369631', env), 'meta')
        self.assertEqual(wm.proveedor_para_envio('whatsapp:+15394301312', env), 'twilio')
        self.assertEqual(wm.proveedor_para_envio(None, env), 'twilio')

    def test_sin_variables_manda_por_twilio_como_antes(self):
        with mock.patch.dict(os.environ, {'TWILIO_WHATSAPP_FROM': FROM_315}, clear=False), \
                mock.patch.dict(os.environ, {'WHATSAPP_PROVIDER_315': ''}), \
                mock.patch.object(whatsapp, 'twilio_client') as tw, \
                mock.patch.object(whatsapp, '_texto_plantilla', return_value='x'), \
                mock.patch.object(whatsapp, '_registrar_mensaje_bd'), \
                mock.patch.object(wm, 'enviar') as meta:
            tw.messages.create.return_value = mock.Mock(sid='SM1', status='queued')
            r = whatsapp.send_template_message('3001234567', 'HX9026ec77b747e611494ecd2280354059',
                                               {'1': 'Ana', '2': 'ok'})
            r2 = whatsapp.send_text_message('3001234567', 'hola')
        self.assertTrue(r['success'] and r2['success'])
        self.assertEqual(tw.messages.create.call_count, 2)
        meta.assert_not_called()


class Payloads(unittest.TestCase):
    def test_las_cuatro_plantillas_de_la_app_estan(self):
        for sid in ('HXfbada3ef5842e7ece844063edc6e2c81', 'HX9026ec77b747e611494ecd2280354059',
                    'HX2bdfa33cf1f2e36fe5f11bd6d735f848', 'HXea23b4e56f1a6e1a0ebda2378355442e'):
            self.assertIn(sid, PLANTILLAS_META)
        self.assertEqual(wm.sids_sin_mapeo({}), [])
        self.assertEqual(wm.sids_sin_mapeo({'TWILIO_TEMPLATE_SUGERENCIAS_SALUD': 'HXotro'}),
                         [('TWILIO_TEMPLATE_SUGERENCIAS_SALUD', 'HXotro')])

    def _cuerpo(self, sid, variables):
        return wm.payload_plantilla('+573001234567', PLANTILLAS_META[sid], variables)

    def test_sugerencias(self):
        p = self._cuerpo('HXfbada3ef5842e7ece844063edc6e2c81', {'1': 'Ana', '2': '1. Agua • 2. Pausas'})
        self.assertEqual(p, {'messaging_product': 'whatsapp', 'to': '573001234567', 'type': 'template',
                             'template': {'name': 'sugerencias_salud_bsl_hxfbada3ef5842e7ece844063edc6e2c81',
                                          'language': {'code': 'es'},
                                          'components': [{'type': 'body', 'parameters': [
                                              {'type': 'text', 'text': 'Ana'},
                                              {'type': 'text', 'text': '1. Agua • 2. Pausas'}]}]}})

    def test_resumen(self):
        p = self._cuerpo('HX9026ec77b747e611494ecd2280354059', {'1': 'Ana', '2': 'Sin hallazgos'})
        self.assertEqual(p['template']['name'], 'resumen_entrevista_hx9026ec77b747e611494ecd2280354059')
        self.assertEqual([x['text'] for x in p['template']['components'][0]['parameters']], ['Ana', 'Sin hallazgos'])

    def test_certificado_listo(self):
        link = 'https://bsl-utilidades-yp78a.ondigitalocean.app/static/solicitar-certificado.html?id=o1'
        p = self._cuerpo('HX2bdfa33cf1f2e36fe5f11bd6d735f848', {'1': 'Ana', '2': link})
        self.assertEqual(p['template']['name'], 'certificado_listo_hx2bdfa33cf1f2e36fe5f11bd6d735f848')
        self.assertEqual(p['template']['components'][0]['parameters'][1]['text'], link)

    def test_link_formulario_empresa_en_cuerpo_id_en_boton(self):
        p = self._cuerpo('HXea23b4e56f1a6e1a0ebda2378355442e', {'1': 'Ana', '2': 'orden_9', '3': 'SIIGO'})
        comps = p['template']['components']
        self.assertEqual(comps[0], {'type': 'body', 'parameters': [{'type': 'text', 'text': 'Ana'},
                                                                   {'type': 'text', 'text': 'SIIGO'}]})
        self.assertEqual(comps[1], {'type': 'button', 'sub_type': 'url', 'index': '0',
                                    'parameters': [{'type': 'text', 'text': 'orden_9'}]})

    def test_variable_vacia_no_se_manda(self):
        with self.assertRaises(wm.EnvioMetaError) as c:
            self._cuerpo('HXea23b4e56f1a6e1a0ebda2378355442e', {'1': 'Ana', '2': 'o', '3': ' '})
        self.assertIn('{{3}}', str(c.exception))

    def test_texto_libre_e_internacional(self):
        self.assertEqual(wm.payload_texto('+15394301312', 'hola'),
                         {'messaging_product': 'whatsapp', 'to': '15394301312', 'type': 'text',
                          'text': {'body': 'hola'}})

    def test_bsuid_no_va_a_meta(self):
        with self.assertRaises(wm.EnvioMetaError):
            wm.payload_texto('whatsapp:CO.abc123', 'hola')

    def test_texto_para_el_chat(self):
        t = wm.texto_plantilla(PLANTILLAS_META['HXea23b4e56f1a6e1a0ebda2378355442e'],
                               {'1': 'Ana', '2': 'orden_9', '3': 'SIIGO'})
        self.assertTrue(t.startswith('Hola Ana! Te escribimos de BSL.'))
        self.assertIn('de la empresa SIIGO debes', t)
        self.assertTrue(t.endswith('\n🔗 https://bsl-plataforma.com/?_id=orden_9'))


class Envio(unittest.TestCase):
    def test_sin_credenciales_no_manda(self):
        post = mock.Mock()
        r = wm.enviar({'x': 1}, env={'WHATSAPP_PROVIDER_315': 'meta'}, post=post)
        self.assertFalse(r['success'])
        self.assertIn('META_WA_LINEA_315_PHONE_ID', r['error'])
        self.assertIn('META_WA_ACCESS_TOKEN', r['error'])
        post.assert_not_called()

    def test_ok_devuelve_wamid(self):
        post = mock.Mock(return_value=_Res(200, {'messages': [{'id': 'wamid.AB'}]}))
        r = wm.enviar({'x': 1}, env=ENV_META, post=post)
        self.assertEqual(r, {'success': True, 'sid': 'wamid.AB', 'status': 'accepted'})
        args, kw = post.call_args
        self.assertEqual(args[0], 'https://graph.facebook.com/v21.0/111222333/messages')
        self.assertEqual(kw['headers']['Authorization'], 'Bearer tok-prueba')
        self.assertEqual(kw['timeout'], 15)

    def test_reintenta_429_y_5xx(self):
        post = mock.Mock(side_effect=[_Res(429, {}), _Res(503, {}), _Res(200, {'messages': [{'id': 'w'}]})])
        esperar = mock.Mock()
        r = wm.enviar({}, env=ENV_META, post=post, esperar=esperar)
        self.assertTrue(r['success'])
        self.assertEqual(post.call_count, 3)
        self.assertEqual([c.args[0] for c in esperar.call_args_list], [2, 4])

    def test_error_de_datos_no_reintenta(self):
        post = mock.Mock(return_value=_Res(400, {'error': {'code': 132001, 'message': 'Template does not exist'}}))
        r = wm.enviar({}, env=ENV_META, post=post, esperar=mock.Mock())
        self.assertFalse(r['success'])
        self.assertIn('132001', r['error'])
        self.assertEqual(post.call_count, 1)

    def test_timeout_no_reintenta(self):
        post = mock.Mock(side_effect=requests.exceptions.ReadTimeout())
        r = wm.enviar({}, env=ENV_META, post=post, esperar=mock.Mock())
        self.assertFalse(r['success'])
        self.assertEqual(post.call_count, 1)

    def test_sin_conexion_reintenta(self):
        razon = NewConnectionError(None, 'refused')
        err = requests.exceptions.ConnectionError(mock.Mock(reason=razon))
        post = mock.Mock(side_effect=[err, _Res(200, {'messages': [{'id': 'w'}]})])
        r = wm.enviar({}, env=ENV_META, post=post, esperar=mock.Mock())
        self.assertTrue(r['success'])


class EnvioPorLa315(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, ENV_META)
        p.start()
        self.addCleanup(p.stop)

    def test_plantilla_va_a_meta_y_se_registra_sin_tocar_twilio(self):
        with mock.patch.object(whatsapp, 'twilio_client') as tw, \
                mock.patch.object(whatsapp, '_registrar_mensaje_bd') as reg, \
                mock.patch.object(wm, 'enviar', return_value={'success': True, 'sid': 'wamid.1',
                                                               'status': 'accepted'}) as meta:
            r = whatsapp.send_template_message('3001234567', 'HX2bdfa33cf1f2e36fe5f11bd6d735f848',
                                               {'1': 'Ana', '2': 'https://x/y'})
        self.assertTrue(r['success'])
        self.assertEqual(meta.call_args.args[0]['to'], '573001234567')
        tw.messages.create.assert_not_called()
        tw.content.v1.contents.assert_not_called()
        celular, contenido, sid = reg.call_args.args
        self.assertEqual((celular, sid), ('+573001234567', 'wamid.1'))
        self.assertIn('https://x/y', contenido)
        self.assertEqual(reg.call_args.kwargs, {'tipo_mensaje': 'template'})

    def test_plantilla_sin_mapeo_falla_sin_twilio(self):
        with mock.patch.object(whatsapp, 'twilio_client') as tw, \
                mock.patch.object(whatsapp, '_registrar_mensaje_bd') as reg, \
                mock.patch.object(wm, 'enviar') as meta:
            r = whatsapp.send_template_message('3001234567', 'HXnoexiste', {'1': 'Ana'})
        self.assertFalse(r['success'])
        self.assertIn('META_PLANTILLA_SIN_MAPEO', r['error'])
        tw.messages.create.assert_not_called()
        meta.assert_not_called()
        reg.assert_not_called()

    def test_texto_libre_va_a_meta(self):
        with mock.patch.object(whatsapp, 'twilio_client') as tw, \
                mock.patch.object(whatsapp, '_registrar_mensaje_bd', return_value=7) as reg, \
                mock.patch.object(wm, 'enviar', return_value={'success': True, 'sid': 'wamid.2',
                                                               'status': 'accepted'}):
            r = whatsapp.send_text_message('3001234567', 'hola')
        self.assertEqual(r['conversacion_id'], 7)
        reg.assert_called_once_with('+573001234567', 'hola', 'wamid.2')
        tw.messages.create.assert_not_called()

    def test_fallo_de_meta_no_registra(self):
        with mock.patch.object(whatsapp, '_registrar_mensaje_bd') as reg, \
                mock.patch.object(wm, 'enviar', return_value={'success': False, 'error': 'Error 131026'}):
            r = whatsapp.send_text_message('3001234567', 'hola')
        self.assertFalse(r['success'])
        reg.assert_not_called()


if __name__ == '__main__':
    unittest.main()
