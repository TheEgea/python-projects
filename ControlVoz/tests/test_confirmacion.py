# Copyright (C) 2026 Eloi Egea
# SPDX-License-Identifier: GPL-3.0-only
"""Confirmación antes de enviar.

Micrófono, voz, teclado, red y procesos son dobles: las pruebas no graban, no
envían nada y no necesitan instalar las dependencias.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
DOBLES = ('speech_recognition', 'pyautogui', 'pyperclip', 'pyttsx3', 'requests')
with mock.patch.dict(sys.modules, {nombre: mock.MagicMock() for nombre in DOBLES}):
    import bloc_notas


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        self.enviar = self.parchear('enviar_al_bot')
        self.parchear('SpeakText')
        self.popen = mock.patch.object(bloc_notas.subprocess, 'Popen').start()
        mock.patch.dict(bloc_notas.CONTACTOS, {'ejemplo': '34XXXXXXXXX'}, clear=True).start()

    def parchear(self, nombre, **opciones):
        return mock.patch.object(bloc_notas, nombre, **opciones).start()

    def dictar(self, *frases):
        """Cada frase es lo que "oye" el asistente; una excepción simula un fallo."""
        self.parchear('escuchar_frase', side_effect=list(frases))
        bloc_notas.enviar_whatsapp()


class Confirmacion(Base):
    AFIRMATIVAS = ('sí', 'si', 'Sí', 'SI', ' sí ', 'sí.', '¡Sí!', '"si",', 'si\u0301')
    NEGATIVAS = ('', '   ', 'no', 'casi', 'sin', 'sip', 's i', 'sí sí', 'sí, envíalo',
                 'no, si no es así', 'creo que sí', 'si no', 'vale', 'claro', 'ok',
                 'cancelar', '...')

    def test_un_si_solo_en_las_dos_preguntas_envia(self):
        for si in self.AFIRMATIVAS:
            with self.subTest(si=si):
                self.enviar.reset_mock()
                self.dictar('hola', si, 'Ejemplo', si)
                self.enviar.assert_called_once_with('34XXXXXXXXX', 'hola')

    def test_otra_respuesta_al_mensaje_cancela(self):
        for respuesta in self.NEGATIVAS:
            with self.subTest(respuesta=respuesta):
                self.enviar.reset_mock()
                # Las frases sobrantes detectan que se vuelva a preguntar
                self.dictar('hola', respuesta, 'hola', 'sí', 'ejemplo', 'sí')
                self.enviar.assert_not_called()

    def test_otra_respuesta_al_contacto_cancela(self):
        for respuesta in self.NEGATIVAS:
            with self.subTest(respuesta=respuesta):
                self.enviar.reset_mock()
                self.dictar('hola', 'sí', 'ejemplo', respuesta, 'ejemplo', 'sí')
                self.enviar.assert_not_called()

    def test_silencio_o_fallo_de_reconocimiento_cancela(self):
        pasos = ('hola', 'sí', 'ejemplo', 'sí')
        for posicion in range(len(pasos)):
            with self.subTest(posicion=posicion):
                self.enviar.reset_mock()
                self.dictar(*pasos[:posicion], TimeoutError(), *pasos[posicion:])
                self.enviar.assert_not_called()

    def test_dictado_vacio_cancela(self):
        self.dictar('  ', 'sí', 'ejemplo', 'sí')
        self.enviar.assert_not_called()

    def test_contacto_desconocido_no_envia(self):
        self.dictar('hola', 'sí', 'nadie', 'sí')
        self.enviar.assert_not_called()


class Escucha(unittest.TestCase):
    def test_el_silencio_tiene_limite_de_tiempo(self):
        with mock.patch.object(bloc_notas, 'sr'), \
                mock.patch.object(bloc_notas, 'recognizer') as recognizer:
            bloc_notas.escuchar_frase()
        self.assertGreater(recognizer.listen.call_args.kwargs.get('timeout') or 0, 0)


class SinBot(Base):
    def test_no_arranca_un_bot_que_no_existe(self):
        with mock.patch.object(bloc_notas, 'ROOT', Path(__file__).parent / 'no-existe'):
            self.dictar('hola', 'no')
        self.popen.assert_not_called()


class Rutas(unittest.TestCase):
    def test_audio_lanza_musica_de_este_repositorio(self):
        with mock.patch.object(bloc_notas.subprocess, 'Popen') as popen:
            bloc_notas.ejecutar_comando('audio')
        self.assertTrue(Path(popen.call_args.args[0][1]).is_file())


if __name__ == '__main__':
    unittest.main()
