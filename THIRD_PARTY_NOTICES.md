# Third-party notices

This repository does not include third-party source code or binaries. The packages below are
installed separately (for example with `pip`) and are distributed under their own licenses,
which the GPL-3.0 license of this repository does not change. License names are as declared in each
package's metadata. Their own dependencies are not listed here.

| Package | Used by | License |
|---|---|---|
| fastapi | Musica | MIT |
| uvicorn | Musica | BSD-3-Clause |
| yt-dlp | Musica | Unlicense |
| spotipy | Musica | MIT |
| python-dotenv | Musica | BSD-3-Clause |
| httpx | Musica gateway | BSD-3-Clause |
| mutagen | Musica gateway and duplicate report | GPL-2.0-or-later |
| rapidfuzz | Musica gateway | MIT |
| defusedxml | Musica gateway | PSF License |
| pytest | Musica tests | MIT |
| pygame | Snake | LGPL |
| openpyxl | Excel | MIT |
| PyAudio | ControlVoz | MIT |
| PyAutoGUI | ControlVoz | BSD |
| pyperclip | ControlVoz | BSD |
| pyttsx3 | ControlVoz | MPL-2.0 |
| requests | ControlVoz | Apache-2.0 |
| SpeechRecognition | ControlVoz | BSD (its package bundles FLAC encoder binaries, GPL) |

External programs, not included: [FFmpeg](https://ffmpeg.org/legal.html) (LGPL or GPL,
depending on the build). The Musica `Dockerfile` also installs [Deno](https://deno.com/) (MIT).

If you distribute a built artifact (Docker image or PyInstaller executable), it contains
third-party software and you must comply with those licenses as well as GPL-3.0.
