# ControlVoz

Voice-controlled desktop assistant. It listens to the microphone, recognises commands in
Spanish, repeats them aloud (text to speech) and runs an action. It was written for Windows.

## What works and what needs something else

| Say | What happens | Needs |
|---|---|---|
| "abrir notas" / "cerrar notas" | Opens / closes Notepad | Windows |
| "saludar" | Pastes a greeting into the active window | |
| "audio" | Starts [Musica](../Musica) | Musica's requirements installed |
| "whatsapp" | Dictates a message and a contact, confirms both and hands them to a bot | **A bot that is not included** |
| "cerrar whatsapp" | Stops the bot, if the assistant started it | The bot |
| "cerrar" | Quits | |

"cerrar notas" and "cerrar whatsapp" stop the last program the assistant started.

### About the WhatsApp command

This project **does not send WhatsApp messages by itself**. It was written to work with a
separate bot (`automatizacion/Mensajeria/bot-test`, started with `npm start`) that **is not
part of this repository**. Without it, you can dictate and confirm a message, but the
assistant answers that it could not be sent.

The assistant sends an HTTP `POST` to `http://localhost:40001/send` with this JSON body, so
you can connect a service of your own:

```json
{"id": "<phone number>", "message": "<text>"}
```

### Confirmation before sending

The assistant reads back the message and then the contact. Each one is accepted only if the
whole answer is "sí" or "si" (case, accents, punctuation and surrounding spaces are ignored).
Any other answer, silence or a recognition error cancels, and so does a contact that is not
in your list. A message or a contact that contains "cancelar" also cancels.

## Contacts

Copy `contactos.example.json` to `contactos.json` in this folder and fill it in. Each entry
maps the name you will say to a phone number with country code, digits only.
`contactos.json` is ignored by git: do not commit it.

## Install and run

Python 3.10 or newer. From the root of the repository:

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r ControlVoz/requirements.txt
python ControlVoz/bloc_notas.py
```

You need a microphone and an internet connection: speech recognition uses Google's web
service, so **what you say is sent to Google**. On Linux, PyAudio, pyttsx3 and pyperclip
also need system packages (PortAudio, eSpeak NG and xclip or similar).

## Tests

```bash
python -m unittest discover -s ControlVoz/tests
```

The microphone, speech, keyboard, network and processes are replaced by test doubles, so the
tests record nothing, send nothing and run without installing the requirements. They have not
been checked against a real microphone or bot.
