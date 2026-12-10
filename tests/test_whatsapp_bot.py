"""Daniel, 10-dic-2026: el asistente no apaga el bot de la 315 al escribir por WhatsApp."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services import whatsapp  # noqa: E402


class _Cursor:
    def __init__(self, existe_conv):
        self.sql = []
        self._existe = existe_conv
        self._ultimo = None

    def execute(self, sql, params=None):
        self.sql.append(sql)
        self._ultimo = sql

    def fetchone(self):
        if 'FROM conversaciones_whatsapp' in self._ultimo:
            return (7,) if self._existe else None
        if 'FROM mensajes_whatsapp' in self._ultimo:
            return None
        return (1,)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _correr(existe_conv):
    cur = _Cursor(existe_conv)
    conn = mock.MagicMock()
    conn.cursor.return_value = cur
    pool = mock.MagicMock()
    pool.connection.return_value.__enter__.return_value = conn
    with mock.patch.object(whatsapp, 'db_pool', pool):
        whatsapp._registrar_mensaje_bd('+573001112233', 'hola', 'SM1')
    return cur.sql


class NoApagaElBot(unittest.TestCase):
    def test_conversacion_existente_no_toca_stopbot(self):
        update = [s for s in _correr(True) if 'UPDATE conversaciones_whatsapp' in s]
        self.assertEqual(len(update), 1)
        self.assertNotIn('stopBot', update[0])

    def test_conversacion_nueva_con_el_bot_encendido(self):
        insert = [s for s in _correr(False) if 'INSERT INTO conversaciones_whatsapp' in s]
        self.assertEqual(len(insert), 1)
        self.assertIn("'cerrada', false, true", insert[0])


if __name__ == '__main__':
    unittest.main()
