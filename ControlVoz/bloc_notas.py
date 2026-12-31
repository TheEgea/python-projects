# Copyright (C) 2026 Eloi Egea
# SPDX-License-Identifier: GPL-3.0-only
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path
import speech_recognition as sr
import pyautogui as pg
import pyperclip
import pyttsx3 as tts
import requests

# Raíz del repositorio (este fichero vive en ControlVoz/)
ROOT = Path(__file__).resolve().parents[1]

recognizer = sr.Recognizer()
proceso=None

saludo='Hola, soy tu asistente de voz. ¿En qué puedo ayudarte?'

# Contactos para WhatsApp (nombre en minúsculas -> teléfono). Se leen de
# contactos.json, que no se sube a git: copia contactos.example.json y rellénalo.
def cargar_contactos(ruta=Path(__file__).with_name('contactos.json')):
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    return {nombre.lower(): telefono for nombre, telefono in datos.items()}

CONTACTOS = cargar_contactos()

def ejecutar_comando(comando):
    global proceso
    if "abrir notas" in comando:
        proceso=subprocess.Popen('notepad.exe')
    elif "saludar" in comando:
        # pg.write no escribe tildes ni "¿": se pega desde el portapapeles
        pyperclip.copy(saludo)
        pg.hotkey('ctrl', 'v')
    elif "cerrar notas" in comando:
        if proceso:
            proceso.terminate()
    elif "audio" in comando:
        musica = ROOT / 'Musica'
        # Se usa el entorno virtual de Musica si existe (lo crea Musica.bat)
        venv_python = musica / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        python = str(venv_python) if venv_python.exists() else sys.executable
        proceso=subprocess.Popen([python, str(musica / 'run.py')], cwd=str(musica))
    # "cerrar whatsapp" va antes que "whatsapp", que también lo contiene
    elif "cerrar whatsapp" in comando:
        if proceso:
            proceso.terminate()
    elif "whatsapp" in comando:
        enviar_whatsapp()
    elif "cerrar" in comando:
        sys.exit()

def escuchar_frase():
    """Escucha una respuesta. Lanza una excepción si hay silencio o no se entiende."""
    with sr.Microphone() as source:
        audio=recognizer.listen(source, timeout=8, phrase_time_limit=30)
    return recognizer.recognize_google(audio, language='es-ES')

def es_afirmacion(respuesta):
    """Solo "sí" o "si", sin nada más: se ignoran mayúsculas, tildes, puntuación y espacios."""
    texto=unicodedata.normalize('NFD', respuesta.casefold())
    texto=''.join(c for c in texto if unicodedata.category(c) != 'Mn')
    while texto and unicodedata.category(texto[0])[0] in 'PZC':
        texto=texto[1:]
    while texto and unicodedata.category(texto[-1])[0] in 'PZC':
        texto=texto[:-1]
    return texto == 'si'

def preguntar(pregunta, confirmacion):
    """Pregunta una vez y pide confirmación. Devuelve None si hay que cancelar."""
    SpeakText(pregunta)
    try:
        respuesta=escuchar_frase()
        if not respuesta.strip() or 'cancelar' in respuesta.lower():
            return None
        SpeakText(f'{confirmacion} {respuesta}')
        return respuesta if es_afirmacion(escuchar_frase()) else None
    except Exception as e:
        # Silencio, micrófono o reconocimiento fallido: ante la duda no se envía
        print(e)
        return None

def enviar_whatsapp():
    global proceso
    # El bot no forma parte de este repositorio: solo se arranca si está
    bot = ROOT / 'automatizacion' / 'Mensajeria' / 'bot-test'
    if bot.is_dir():
        npm_cmd = 'npm.cmd' if os.name == 'nt' else 'npm'
        proceso=subprocess.Popen([npm_cmd, 'start'], cwd=str(bot))
        SpeakText('Bot de whatsapp activado')
    mensaje=preguntar('¿Qué mensaje quieres enviar?', '¿Es correcto este mensaje?')
    if mensaje is None:
        SpeakText('Cancelado. No se envía nada.')
        return
    contacto=preguntar('¿A quién quieres enviar el mensaje?', '¿Es correcto este contacto?')
    if contacto is None:
        SpeakText('Cancelado. No se envía nada.')
        return
    telefono=CONTACTOS.get(contacto.strip().lower())
    if telefono is None:
        # Nunca enviar a un número por defecto si el nombre no se reconoce
        SpeakText(f'No conozco a {contacto}. No se envía nada.')
        return
    resp=enviar_al_bot(telefono, mensaje)
    SpeakText('Mensaje enviado' if resp is not None and resp.ok else 'No se ha podido enviar el mensaje')

def escuchar_comandos():
    print('Escuchando...')
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source)
        audio=recognizer.listen(source)
        try:
            comando=recognizer.recognize_google(audio, language='es-ES')
            print('Comando: ', comando)
            SpeakText(comando)
            ejecutar_comando(comando.lower())
        except Exception as e:
            print(e)
            print('No se ha entendido el comando')

def SpeakText(command):
    engine = tts.init()
    engine.say(command)
    engine.runAndWait()


def enviar_al_bot(telefono: str, mensaje: str):
    """Pide al bot local que envíe el mensaje. Devuelve None si no contesta."""
    try:
        return requests.post('http://localhost:40001/send', json={'id': telefono, 'message': mensaje}, timeout=10)
    except Exception as e:
        print(e)
        return None


if __name__ == '__main__':
    while True:
        escuchar_comandos()
