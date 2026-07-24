#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Listening EOI Trainer v11
=======================

Programa local para crear ejercicios de listening a partir de:
1) uno o varios audios del ordenador,
2) una URL directa a audio/vídeo/RSS,
3) el nombre de un podcast.

Salida:
- Página HTML interactiva que se abre en el navegador.
- Clips de audio para los ejercicios.
- PDF de ejercicios.
- PDF con answer key.
- PDF limpio con el transcript completo del audio inicial.
- PDF adicional con el transcript completo y marcas de tiempo detalladas.

Notas importantes:
- La transcripción se hace con faster-whisper en local.
- La generación de ejercicios puede usar OpenAI API si configuras tu API key.
- Si no hay API key, conexión a internet o la API falla, usa el generador básico local.

Probado como script de escritorio. Está pensado para ejecutarse desde VS Code o terminal.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import hashlib
import importlib.util
import json
import os

# -----------------------------------------------------------------------------
# CONFIGURACIÓN TEMPRANA DE HUGGING FACE
# -----------------------------------------------------------------------------
# faster-whisper descarga sus modelos desde Hugging Face. En Windows es habitual
# que aparezcan avisos sobre symlinks o peticiones sin autenticar. No son errores,
# pero ensucian la consola y pueden confundir al usuario. Estas variables deben
# definirse ANTES de importar cualquier librería que use huggingface_hub.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
import random
import re
import shutil
import subprocess
import sys
import textwrap
import threading
import time
import traceback
import urllib.parse
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


# -----------------------------------------------------------------------------
# CONFIGURACIÓN GENERAL
# -----------------------------------------------------------------------------

APP_NAME = "Listening EOI Trainer"

# Modelo recomendado para empezar:
# - "tiny": muy rápido, menos preciso.
# - "base": rápido y suficiente para crear ejercicios generales.
# - "small": mejor calidad, bastante más lento.
# - "medium": más preciso, pero no recomendable si quieres rapidez en CPU.
#
# En v7 usamos "base" por defecto para reducir el tiempo del paso
# "Transcribiendo...". Puedes cambiarlo a "small" si priorizas calidad.
WHISPER_MODEL_SIZE = "base"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"

# Ajustes de transcripción. beam_size=1 es más rápido que beam_size=5.
# Si quieres máxima calidad, puedes subirlo a 5, pero tardará más.
WHISPER_BEAM_SIZE = 1
WHISPER_BEST_OF = 1
WHISPER_VAD_FILTER = True
WHISPER_CONDITION_ON_PREVIOUS_TEXT = False

# Para que los ejercicios cambien cada vez, deja RANDOM_SEED = None.
# Para resultados reproducibles, pon un número, por ejemplo 42.
RANDOM_SEED: Optional[int] = None

# En v7 la salida se crea en el Escritorio del sistema.
# Cada podcast/audio tendrá su propia carpeta principal.
# Ejemplo: Escritorio / Nombre del podcast / Episodio_20260506_101500
OUTPUT_ROOT: Optional[Path] = None

# Servidores web locales abiertos para mostrar la interfaz de resultados.
# Se mantienen vivos hasta que el usuario pulse INTRO al final del programa.
WEB_SERVERS: List[Any] = []

# ----------------------------------------------------------------------------
# MODO WEB LOCAL
# ----------------------------------------------------------------------------
# v11 elimina el acceso por iPad/red remota. La interfaz se abre únicamente en
# el navegador por defecto del mismo ordenador que ejecuta la aplicación.
# Esto simplifica firewall, puertos y seguridad.
LOCAL_ONLY_BIND_HOST = "127.0.0.1"

# Caché de transcripción: si vuelves a procesar el mismo audio con el mismo modelo,
# no se retranscribe desde cero. Esto es la mejora más importante de velocidad.
USE_TRANSCRIPTION_CACHE = True

# -----------------------------------------------------------------------------
# GENERACIÓN AVANZADA DE EJERCICIOS CON OPENAI, OPCIONAL
# -----------------------------------------------------------------------------
# Pon aquí tu API key antes de compilar, por ejemplo:
# OPENAI_API_KEY = "sk-......."
#
# RECOMENDACIÓN DE SEGURIDAD:
# no publiques ni compartas una versión del código con tu API key incrustada.
# También puedes dejarla vacía y definir la variable de entorno OPENAI_API_KEY.
# Si no hay API key, no hay internet o la API falla, el programa vuelve
# automáticamente al generador básico local y avisa del motivo.
USE_OPENAI_GENERATION = True
OPENAI_API_KEY = "sk-..............."
OPENAI_MODEL = "gpt-4o-mini"
OPENAI_TIMEOUT_SECONDS = 90
OPENAI_MAX_RETRIES = 2
OPENAI_RETRY_BASE_SECONDS = 2

# Paquetes de Python necesarios. El script los instalará si faltan.
REQUIRED_PACKAGES: List[Tuple[str, str]] = [
    ("requests", "requests"),
    ("feedparser", "feedparser"),
    ("yt_dlp", "yt-dlp"),
    ("faster_whisper", "faster-whisper"),
    ("imageio_ffmpeg", "imageio-ffmpeg"),
    ("certifi", "certifi"),
    ("reportlab", "reportlab"),
]

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".wma", ".opus"}
VIDEO_OR_STREAM_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_OR_STREAM_EXTENSIONS

# Stopwords sencillas para seleccionar palabras útiles.
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "doing", "for", "from", "had", "has",
    "have", "having", "he", "her", "here", "hers", "him", "his", "how", "i",
    "if", "in", "into", "is", "it", "its", "just", "like", "me", "my", "no",
    "not", "of", "on", "or", "our", "ours", "she", "so", "some", "that", "the",
    "their", "them", "then", "there", "these", "they", "this", "those", "to", "up",
    "was", "we", "were", "what", "when", "where", "which", "who", "why", "will",
    "with", "would", "you", "your", "yours", "about", "after", "all", "also",
    "because", "before", "more", "most", "one", "out", "over", "said", "say", "says",
    "than", "very", "way", "well", "get", "got", "going", "really", "actually",
    "kind", "sort", "thing", "things", "people", "make", "made", "much", "many",
    "time", "new", "now", "know", "think", "want", "see", "look", "right",
}

COMMON_PHRASAL_VERBS = {
    "back up", "break down", "bring up", "call off", "carry on", "check in",
    "come across", "come back", "come up", "cut down", "find out", "get along",
    "get away", "get back", "get on", "get over", "give up", "go ahead",
    "go back", "go on", "grow up", "hold on", "keep up", "look after",
    "look for", "look forward", "look into", "look up", "make up", "pick up",
    "point out", "put off", "put on", "run out", "set up", "show up",
    "take off", "take on", "take over", "turn down", "turn into", "turn off",
    "turn on", "work out",
}


# -----------------------------------------------------------------------------
# UTILIDADES BÁSICAS
# -----------------------------------------------------------------------------


def log(message: str) -> None:
    """Imprime mensajes de control por consola con hora."""
    now = _dt.datetime.now().strftime("%H:%M:%S")
    print(f"[{now}] {message}", flush=True)


def check_python_version() -> None:
    if sys.version_info < (3, 9):
        raise RuntimeError(
            "Este script necesita Python 3.9 o superior. "
            "Instala una versión reciente de Python y vuelve a intentarlo."
        )


def ensure_packages() -> None:
    """Comprueba e instala los paquetes necesarios si faltan."""
    missing: List[str] = []
    for import_name, pip_name in REQUIRED_PACKAGES:
        if importlib.util.find_spec(import_name) is None:
            missing.append(pip_name)

    if not missing:
        log("Todas las librerías de Python necesarias están instaladas.")
        return

    log("Faltan librerías. Instalando: " + ", ".join(missing))
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", *missing]
    subprocess.check_call(cmd)
    log("Instalación finalizada.")


def sanitize_filename(name: str, max_len: int = 90) -> str:
    """Crea un nombre de archivo seguro."""
    name = re.sub(r"[\\/:*?\"<>|]+", "_", name)
    name = re.sub(r"\s+", " ", name).strip()
    name = name or "audio"
    return name[:max_len].strip(" ._")


def get_desktop_dir() -> Path:
    """Devuelve la carpeta Escritorio/Desktop y la crea si no existe."""
    home = Path.home()
    candidates = [home / "Desktop", home / "Escritorio"]
    for candidate in candidates:
        if candidate.exists():
            return candidate

    # En algunos Windows/Mac con idioma distinto puede no existir todavía.
    desktop = home / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    return desktop


def unique_path(path: Path) -> Path:
    """Si un archivo ya existe, añade contador: archivo_2.mp3, archivo_3.mp3..."""
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 2
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def output_base_for_group(group_name: str) -> Path:
    """Carpeta principal en el Escritorio para un podcast/audio."""
    safe_group = sanitize_filename(group_name, max_len=80)
    base = get_desktop_dir() / safe_group
    base.mkdir(parents=True, exist_ok=True)
    return base


def seconds_to_timestamp(seconds: float) -> str:
    seconds_int = max(0, int(round(seconds)))
    h = seconds_int // 3600
    m = (seconds_int % 3600) // 60
    s = seconds_int % 60
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def is_url(value: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


def url_extension(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    return Path(parsed.path).suffix.lower()


def truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[:max_words]).rstrip(",.;:!") + "..."


def split_sentences(text: str) -> List[str]:
    """Separador de frases sencillo y suficiente para crear ejercicios."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    cleaned = []
    for p in parts:
        p = p.strip(" \t\n\r-–—")
        if len(p.split()) >= 5:
            cleaned.append(p)
    return cleaned


def word_tokens(text: str) -> List[str]:
    return re.findall(r"[A-Za-z][A-Za-z'’-]*", text)


def content_words(text: str, min_len: int = 4) -> List[str]:
    words = []
    for w in word_tokens(text):
        clean = w.lower().strip("'’-")
        if len(clean) >= min_len and clean not in STOPWORDS:
            words.append(clean)
    return words


# -----------------------------------------------------------------------------
# GUI TKINTER: ENTRADA DEL USUARIO
# -----------------------------------------------------------------------------


@dataclass
class SourceInput:
    kind: str  # "files", "url", "podcast"
    value: Any


@dataclass
class AudioJob:
    """Un audio local con metadatos para nombrar carpetas y resultados."""
    path: Path
    display_title: str
    output_group: str


def choose_sources_with_tkinter() -> List[SourceInput]:
    """Muestra un cuadro de diálogo Tkinter para elegir archivos, URL o podcast."""
    import tkinter as tk
    from tkinter import filedialog, messagebox

    sources: List[SourceInput] = []
    selected_files: List[str] = []

    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("720x460")
    root.resizable(False, False)

    title = tk.Label(
        root,
        text="Crea ejercicios de listening desde audio, URL o podcast",
        font=("Segoe UI", 15, "bold"),
    )
    title.pack(pady=(18, 6))

    info = tk.Label(
        root,
        text=(
            "Elige una o varias fuentes. Si seleccionas archivos y también escribes una URL/podcast, "
            "se procesará todo."
        ),
        wraplength=650,
        justify="center",
    )
    info.pack(pady=(0, 14))

    files_frame = tk.LabelFrame(root, text="1) Audio previamente descargado", padx=12, pady=10)
    files_frame.pack(fill="x", padx=18, pady=6)

    files_label_var = tk.StringVar(value="No hay archivos seleccionados")

    def pick_files() -> None:
        nonlocal selected_files
        paths = filedialog.askopenfilenames(
            title="Selecciona uno o varios archivos de audio/vídeo",
            filetypes=[
                ("Audio/vídeo", "*.mp3 *.m4a *.wav *.ogg *.flac *.aac *.wma *.opus *.mp4 *.mkv *.webm *.mov *.avi"),
                ("Todos los archivos", "*.*"),
            ],
        )
        selected_files = list(paths)
        files_label_var.set(f"{len(selected_files)} archivo(s) seleccionado(s)" if selected_files else "No hay archivos seleccionados")

    tk.Button(files_frame, text="Seleccionar archivos", command=pick_files, width=22).pack(side="left")
    tk.Label(files_frame, textvariable=files_label_var).pack(side="left", padx=14)

    url_frame = tk.LabelFrame(root, text="2) Enlace URL con audio/vídeo/RSS", padx=12, pady=10)
    url_frame.pack(fill="x", padx=18, pady=6)
    url_entry = tk.Entry(url_frame, width=88)
    url_entry.pack(fill="x")
    url_entry.insert(0, "")

    podcast_frame = tk.LabelFrame(root, text="3) Nombre del podcast", padx=12, pady=10)
    podcast_frame.pack(fill="x", padx=18, pady=6)
    podcast_entry = tk.Entry(podcast_frame, width=88)
    podcast_entry.pack(fill="x")
    podcast_entry.insert(0, "")

    buttons_frame = tk.Frame(root)
    buttons_frame.pack(pady=18)

    def start() -> None:
        if selected_files:
            sources.append(SourceInput("files", selected_files))

        url_value = url_entry.get().strip()
        if url_value:
            if not is_url(url_value):
                messagebox.showerror("URL no válida", "La URL debe empezar por http:// o https://")
                return
            sources.append(SourceInput("url", url_value))

        podcast_value = podcast_entry.get().strip()
        if podcast_value:
            sources.append(SourceInput("podcast", podcast_value))

        if not sources:
            messagebox.showwarning("Falta una fuente", "Selecciona un archivo, escribe una URL o introduce un podcast.")
            return

        root.destroy()

    def cancel() -> None:
        root.destroy()

    tk.Button(buttons_frame, text="Crear ejercicios", command=start, width=22, height=2).pack(side="left", padx=8)
    tk.Button(buttons_frame, text="Cancelar", command=cancel, width=16, height=2).pack(side="left", padx=8)

    root.mainloop()
    return sources


def choose_from_list_gui(title: str, prompt: str, options: Sequence[str]) -> Optional[int]:
    """Muestra una lista en Tkinter y devuelve el índice elegido."""
    import tkinter as tk
    from tkinter import messagebox

    if not options:
        return None

    selected: Dict[str, Optional[int]] = {"index": None}
    root = tk.Tk()
    root.title(title)
    root.geometry("820x520")

    tk.Label(root, text=prompt, font=("Segoe UI", 12, "bold"), wraplength=760).pack(padx=14, pady=(14, 8))

    frame = tk.Frame(root)
    frame.pack(fill="both", expand=True, padx=14, pady=8)

    scrollbar = tk.Scrollbar(frame)
    scrollbar.pack(side="right", fill="y")

    listbox = tk.Listbox(frame, yscrollcommand=scrollbar.set, font=("Segoe UI", 10))
    for opt in options:
        listbox.insert("end", opt)
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=listbox.yview)

    if options:
        listbox.selection_set(0)

    def accept() -> None:
        sel = listbox.curselection()
        if not sel:
            messagebox.showwarning("Selecciona una opción", "Debes seleccionar un elemento de la lista.")
            return
        selected["index"] = int(sel[0])
        root.destroy()

    def cancel() -> None:
        selected["index"] = None
        root.destroy()

    buttons = tk.Frame(root)
    buttons.pack(pady=12)
    tk.Button(buttons, text="Aceptar", command=accept, width=18).pack(side="left", padx=8)
    tk.Button(buttons, text="Cancelar", command=cancel, width=14).pack(side="left", padx=8)

    root.mainloop()
    return selected["index"]



def show_error_message_gui(title: str, message: str) -> None:
    """Muestra un aviso sencillo sin cerrar el programa."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        # Si Tkinter no puede mostrar la ventana, dejamos al menos el log.
        log(f"{title}: {message}")


class SourceUnavailableError(RuntimeError):
    """Error controlado cuando una fuente no permite descarga o no está accesible."""


def explain_download_error(exc: Exception) -> str:
    """Convierte errores técnicos de descarga en un mensaje comprensible."""
    raw = str(exc)
    low = raw.lower()
    if "403" in low or "forbidden" in low:
        reason = "el servidor ha rechazado la descarga, probablemente por permisos o derechos de acceso"
    elif "404" in low or "not found" in low:
        reason = "el enlace no existe o el episodio ya no está disponible"
    elif "401" in low or "unauthorized" in low:
        reason = "el recurso requiere autenticación"
    elif "drm" in low or "protected" in low or "copyright" in low:
        reason = "el contenido parece estar protegido o no permite descarga"
    elif "timed out" in low or "timeout" in low:
        reason = "la conexión ha tardado demasiado en responder"
    elif "unsupported url" in low or "no suitable" in low:
        reason = "la web no está soportada por el descargador"
    else:
        reason = "no se ha podido obtener el audio desde esa fuente"
    return (
        "No se ha podido descargar o preparar el audio seleccionado.\n\n"
        f"Motivo probable: {reason}.\n\n"
        "El programa volverá al selector para que elijas otro archivo, URL o podcast.\n\n"
        f"Detalle técnico: {raw[:700]}"
    )


# -----------------------------------------------------------------------------
# DESCARGA Y RESOLUCIÓN DE FUENTES
# -----------------------------------------------------------------------------


def import_runtime_dependencies() -> Dict[str, Any]:
    """Importa paquetes externos después de comprobar/instalar dependencias.

    En v6 ya no usamos pydub para cortar clips. La razón es práctica:
    pydub necesita ffprobe para leer metadatos del audio y eso suele fallar
    en Windows cuando FFmpeg viene empaquetado con imageio-ffmpeg.

    Ahora cortamos los clips llamando directamente a FFmpeg, que sí viene
    incluido con imageio-ffmpeg. Menos dependencias, menos sustos.
    """
    import requests
    import feedparser
    import yt_dlp
    import imageio_ffmpeg
    import certifi
    from faster_whisper import WhisperModel

    try:
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "No se pudo localizar FFmpeg mediante imageio-ffmpeg.\n"
            "Prueba a ejecutar: python -m pip install --upgrade imageio-ffmpeg"
        ) from exc

    os.environ["IMAGEIO_FFMPEG_EXE"] = ffmpeg_path
    os.environ["PATH"] = str(Path(ffmpeg_path).parent) + os.pathsep + os.environ.get("PATH", "")

    # En algunos macOS antiguos, especialmente Big Sur, Python puede no encontrar
    # bien los certificados del sistema al descargar HTTPS. certifi aporta un
    # paquete de certificados actualizado y portable.
    ca_bundle = certifi.where()
    os.environ.setdefault("SSL_CERT_FILE", ca_bundle)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_bundle)

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    return {
        "requests": requests,
        "feedparser": feedparser,
        "yt_dlp": yt_dlp,
        "WhisperModel": WhisperModel,
        "imageio_ffmpeg": imageio_ffmpeg,
        "certifi": certifi,
        "ffmpeg_path": ffmpeg_path,
        "pdf": {
            "colors": colors,
            "TA_CENTER": TA_CENTER,
            "A4": A4,
            "ParagraphStyle": ParagraphStyle,
            "getSampleStyleSheet": getSampleStyleSheet,
            "cm": cm,
            "PageBreak": PageBreak,
            "Paragraph": Paragraph,
            "SimpleDocTemplate": SimpleDocTemplate,
            "Spacer": Spacer,
            "Table": Table,
            "TableStyle": TableStyle,
            "pdfmetrics": pdfmetrics,
            "TTFont": TTFont,
        },
    }

def configure_ffmpeg(deps: Dict[str, Any]) -> str:
    """Configura FFmpeg usando imageio-ffmpeg y devuelve la ruta del ejecutable."""
    ffmpeg_path = deps.get("ffmpeg_path") or deps["imageio_ffmpeg"].get_ffmpeg_exe()
    os.environ["IMAGEIO_FFMPEG_EXE"] = ffmpeg_path
    os.environ["PATH"] = str(Path(ffmpeg_path).parent) + os.pathsep + os.environ.get("PATH", "")
    log(f"FFmpeg configurado: {ffmpeg_path}")
    return ffmpeg_path


def browser_like_headers(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Cabeceras HTTP más parecidas a un navegador real.

    Algunos servidores de podcasts/CDN aceptan la descarga en Windows pero
    rechazan peticiones demasiado genéricas en macOS o en apps empaquetadas.
    Estas cabeceras reducen falsos bloqueos por User-Agent, redirecciones o CDN.
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36 ListeningEOITrainer/11"
        ),
        "Accept": "audio/mpeg,audio/*;q=0.9,video/*;q=0.8,*/*;q=0.7",
        "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
        "Connection": "keep-alive",
    }
    if extra:
        headers.update(extra)
    return headers


def safe_requests_session(deps: Dict[str, Any]) -> Any:
    """Crea una sesión requests con certificados portables y cabeceras robustas."""
    requests = deps["requests"]
    session = requests.Session()
    session.headers.update(browser_like_headers())
    try:
        session.verify = deps["certifi"].where()
    except Exception:
        pass
    return session


def log_response_debug(response: Any) -> None:
    """Muestra datos útiles de una respuesta HTTP sin volcar información sensible."""
    try:
        ctype = response.headers.get("Content-Type", "")
        clen = response.headers.get("Content-Length", "")
        final_url = getattr(response, "url", "")
        server = response.headers.get("Server", "")
        location = response.headers.get("Location", "")
        log(f"HTTP {response.status_code} | Content-Type: {ctype or 'desconocido'} | Tamaño: {clen or 'desconocido'}")
        if server:
            log(f"Servidor HTTP: {server}")
        if final_url:
            log(f"URL final tras redirecciones: {final_url}")
        if location:
            log(f"Cabecera Location: {location}")
    except Exception as exc:
        log(f"No se pudo mostrar diagnóstico HTTP completo: {exc}")


def log_download_step(step: str, detail: str = "") -> None:
    """Log uniforme para depurar búsqueda/descarga de podcasts y URLs."""
    if detail:
        log(f"DESCARGA | {step}: {detail}")
    else:
        log(f"DESCARGA | {step}")

def download_direct_audio(
    url: str,
    target_dir: Path,
    deps: Dict[str, Any],
    desired_base_name: Optional[str] = None,
) -> Path:
    """Descarga una URL directa de audio y permite elegir un nombre limpio."""
    requests = deps["requests"]
    target_dir.mkdir(parents=True, exist_ok=True)

    parsed = urllib.parse.urlparse(url)
    original_name = Path(parsed.path).name or "audio_descargado.mp3"
    original_ext = Path(original_name).suffix.lower()
    ext = original_ext if original_ext in MEDIA_EXTENSIONS else ".mp3"

    if desired_base_name:
        name = sanitize_filename(desired_base_name, max_len=120) + ext
    else:
        name = sanitize_filename(original_name, max_len=120)
        if not Path(name).suffix:
            name += ext

    out_path = unique_path(target_dir / name)

    log_download_step("inicio descarga directa", url)
    log_download_step("archivo destino", str(out_path))
    try:
        session = safe_requests_session(deps)
        log_download_step("cabeceras HTTP", str(dict(session.headers)))
        with session.get(url, stream=True, timeout=(20, 180), allow_redirects=True) as r:
            log_response_debug(r)
            r.raise_for_status()
            bytes_written = 0
            with open(out_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 512):
                    if chunk:
                        f.write(chunk)
                        bytes_written += len(chunk)
            log_download_step("bytes descargados", str(bytes_written))
    except Exception as exc:
        try:
            if out_path.exists():
                out_path.unlink()
        except Exception:
            pass
        raise SourceUnavailableError(explain_download_error(exc)) from exc

    if not out_path.exists() or out_path.stat().st_size < 1024:
        raise SourceUnavailableError(
            "La descarga terminó, pero el archivo generado parece vacío o inválido. "
            "Elige otro recurso."
        )
    log(f"Audio descargado: {out_path}")
    return out_path

def download_with_ytdlp(url: str, target_dir: Path, deps: Dict[str, Any], ffmpeg_path: str) -> Path:
    """Descarga audio desde webs compatibles con yt-dlp."""
    yt_dlp = deps["yt_dlp"]
    target_dir.mkdir(parents=True, exist_ok=True)

    log_download_step("fallback yt-dlp", url)
    log("Descargando con yt-dlp. Esto puede tardar según la web y la duración del audio.")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(target_dir / "%(title).90s.%(ext)s"),
        "noplaylist": True,
        "quiet": False,
        "no_warnings": False,
        "ffmpeg_location": str(Path(ffmpeg_path).parent),
        "http_headers": browser_like_headers(),
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 60,
        "extractor_retries": 3,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }

    before = set(target_dir.glob("*"))
    log_download_step("yt-dlp carpeta destino", str(target_dir))
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            guessed = Path(ydl.prepare_filename(info)).with_suffix(".mp3")
            if guessed.exists():
                log(f"Audio descargado: {guessed}")
                return guessed
    except Exception as exc:
        raise SourceUnavailableError(explain_download_error(exc)) from exc

    after = set(target_dir.glob("*"))
    new_files = sorted(after - before, key=lambda p: p.stat().st_mtime, reverse=True)
    mp3s = [p for p in new_files if p.suffix.lower() == ".mp3"]
    if mp3s:
        log(f"Audio descargado: {mp3s[0]}")
        return mp3s[0]

    all_files = sorted(target_dir.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if all_files:
        log(f"Archivo descargado: {all_files[0]}")
        return all_files[0]

    raise RuntimeError("yt-dlp no devolvió ningún archivo descargado.")


def get_audio_url_from_feed_entry(entry: Any) -> Optional[str]:
    """Extrae la URL de audio de una entrada RSS de podcast."""
    # Formato habitual: entry.enclosures[0].href
    for enc in getattr(entry, "enclosures", []) or []:
        href = enc.get("href") if isinstance(enc, dict) else getattr(enc, "href", None)
        enc_type = enc.get("type", "") if isinstance(enc, dict) else getattr(enc, "type", "")
        if href and ("audio" in enc_type or Path(urllib.parse.urlparse(href).path).suffix.lower() in AUDIO_EXTENSIONS):
            return href

    # Plan B: buscar links de tipo audio.
    for link in getattr(entry, "links", []) or []:
        href = link.get("href") if isinstance(link, dict) else getattr(link, "href", None)
        link_type = link.get("type", "") if isinstance(link, dict) else getattr(link, "type", "")
        if href and ("audio" in link_type or Path(urllib.parse.urlparse(href).path).suffix.lower() in AUDIO_EXTENSIONS):
            return href
    return None


def try_parse_rss_url(url: str, deps: Dict[str, Any]) -> Optional[Any]:
    """Intenta interpretar una URL como feed RSS/Atom.

    En macOS empaquetado, algunos feeds fallan si feedparser intenta abrirlos por
    su cuenta. Por eso primero descargamos el XML con requests + certifi + headers
    de navegador y luego se lo pasamos a feedparser como bytes.
    """
    feedparser = deps["feedparser"]
    log_download_step("comprobar RSS/Atom", url)

    feed = None
    try:
        session = safe_requests_session(deps)
        log_download_step("solicitando feed con requests")
        response = session.get(url, timeout=(20, 60), allow_redirects=True)
        log_response_debug(response)
        response.raise_for_status()
        log_download_step("feed descargado", f"{len(response.content)} bytes")
        feed = feedparser.parse(response.content)
        log_download_step("feedparser", f"bozo={getattr(feed, 'bozo', None)} | entradas={len(getattr(feed, 'entries', []) or [])}")
        if getattr(feed, "bozo", False):
            log_download_step("feedparser warning", str(getattr(feed, "bozo_exception", "desconocido")))
    except Exception as exc:
        log_download_step("fallo requests/feed robusto", str(exc))
        log("No se pudo leer el feed con descarga robusta. Se intenta método feedparser directo.")
        try:
            feed = feedparser.parse(url)
            log_download_step("feedparser directo", f"bozo={getattr(feed, 'bozo', None)} | entradas={len(getattr(feed, 'entries', []) or [])}")
        except Exception as exc2:
            log_download_step("fallo feedparser directo", str(exc2))
            feed = None

    if feed is not None and getattr(feed, "entries", None):
        entries_count = len(feed.entries)
        audio_count = sum(1 for e in feed.entries[:50] if get_audio_url_from_feed_entry(e))
        log_download_step("feed analizado", f"entradas={entries_count} | entradas con audio en primeras 50={audio_count}")
        if audio_count > 0:
            return feed

    log_download_step("resultado RSS", "no se detectó feed válido con audio")
    return None


def choose_episode_from_feed(feed: Any) -> Optional[Dict[str, str]]:
    """Permite elegir un episodio de podcast y devuelve URL + título."""
    entries = []
    labels = []
    log_download_step("analizando episodios del feed")
    for i, entry in enumerate(feed.entries[:50], start=1):
        audio_url = get_audio_url_from_feed_entry(entry)
        title = getattr(entry, "title", "Episodio sin título")
        published = getattr(entry, "published", "") or getattr(entry, "updated", "")
        if not audio_url:
            log_download_step("episodio sin audio", f"#{i}: {title}")
            continue
        log_download_step("episodio con audio", f"#{i}: {title} | {audio_url}")
        labels.append(f"{title}  |  {published}")
        entries.append({"entry": entry, "audio_url": audio_url, "episode_title": title})

    log_download_step("episodios seleccionables", str(len(entries)))
    if not entries:
        return None

    idx = choose_from_list_gui(
        "Elegir episodio",
        "Selecciona el episodio que quieres usar para crear los ejercicios:",
        labels,
    )
    if idx is None:
        return None
    return entries[idx]

def search_podcast_by_name(query: str, deps: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Busca un podcast por nombre usando la iTunes Search API."""
    requests = deps["requests"]
    log_download_step("búsqueda podcast", query)
    params = {
        "term": query,
        "media": "podcast",
        "entity": "podcast",
        "limit": 12,
        "country": "US",
    }
    session = safe_requests_session(deps)
    log_download_step("iTunes Search API parámetros", str(params))
    response = session.get("https://itunes.apple.com/search", params=params, timeout=(15, 45))
    log_response_debug(response)
    response.raise_for_status()
    data = response.json()
    results = data.get("results", [])
    log_download_step("iTunes resultados recibidos", str(len(results)))
    candidates = [r for r in results if r.get("feedUrl")]
    log_download_step("iTunes candidatos con feed", str(len(candidates)))

    if not candidates:
        log("No se encontraron podcasts con feed RSS en la búsqueda.")
        return None

    labels = []
    for r in candidates:
        title = r.get("collectionName", "Podcast sin título")
        author = r.get("artistName", "Autor desconocido")
        labels.append(f"{title} — {author}")

    idx = choose_from_list_gui(
        "Elegir podcast",
        "Selecciona el podcast correcto:",
        labels,
    )
    if idx is None:
        return None

    selected = candidates[idx]
    podcast_title = selected.get("collectionName", query)
    feed_url = selected["feedUrl"]
    log(f"Podcast elegido: {podcast_title}")
    log(f"Feed RSS: {feed_url}")
    return {"feed_url": feed_url, "podcast_title": podcast_title}

def resolve_source_to_audio_file(
    source: SourceInput,
    deps: Dict[str, Any],
    ffmpeg_path: str,
) -> List[AudioJob]:
    """Convierte una entrada del usuario en uno o varios trabajos de audio."""

    if source.kind == "files":
        jobs: List[AudioJob] = []
        for raw_path in source.value:
            p = Path(raw_path)
            if not p.exists():
                raise FileNotFoundError(f"No existe el archivo: {p}")
            jobs.append(AudioJob(path=p, display_title=p.stem, output_group=p.stem))
        return jobs

    if source.kind == "url":
        url = str(source.value).strip()
        log_download_step("fuente URL recibida", url)
        group = "Listening EOI Trainer"
        downloads_dir = output_base_for_group(group) / "downloads"

        # Primero intentamos RSS.
        feed = try_parse_rss_url(url, deps)
        if feed is not None:
            episode = choose_episode_from_feed(feed)
            if not episode:
                raise RuntimeError("No se seleccionó ningún episodio del feed.")
            title = episode.get("episode_title") or "Episodio descargado"
            audio_path = download_direct_audio(
                episode["audio_url"],
                downloads_dir,
                deps,
                desired_base_name=title,
            )
            return [AudioJob(path=audio_path, display_title=title, output_group=group)]

        ext = url_extension(url)
        log_download_step("extensión detectada en URL", ext or "sin extensión")
        if ext in AUDIO_EXTENSIONS:
            parsed = urllib.parse.urlparse(url)
            title = Path(parsed.path).stem or "Audio descargado"
            audio_path = download_direct_audio(url, downloads_dir, deps, desired_base_name=title)
            return [AudioJob(path=audio_path, display_title=title, output_group=group)]

        audio_path = download_with_ytdlp(url, downloads_dir, deps, ffmpeg_path)
        return [AudioJob(path=audio_path, display_title=audio_path.stem, output_group=group)]

    if source.kind == "podcast":
        log_download_step("fuente podcast recibida", str(source.value))
        podcast = search_podcast_by_name(str(source.value), deps)
        if not podcast:
            raise RuntimeError("No se pudo encontrar el podcast indicado.")

        podcast_title = podcast["podcast_title"]
        base_dir = output_base_for_group(podcast_title)
        downloads_dir = base_dir / "downloads"

        feed = try_parse_rss_url(podcast["feed_url"], deps)
        if feed is None:
            raise RuntimeError("Se encontró el podcast, pero no se pudo leer su feed RSS.")

        episode = choose_episode_from_feed(feed)
        if not episode:
            raise RuntimeError("No se seleccionó ningún episodio.")

        episode_title = episode.get("episode_title") or podcast_title
        # Evitamos nombres tipo default.mp3 usando podcast + episodio.
        desired_name = f"{podcast_title} - {episode_title}"
        audio_path = download_direct_audio(
            episode["audio_url"],
            downloads_dir,
            deps,
            desired_base_name=desired_name,
        )
        return [AudioJob(path=audio_path, display_title=episode_title, output_group=podcast_title)]

    raise ValueError(f"Tipo de fuente no reconocido: {source.kind}")


# -----------------------------------------------------------------------------
# TRANSCRIPCIÓN Y CLIPS
# -----------------------------------------------------------------------------


WHISPER_MODEL_CACHE: Dict[str, Any] = {}


def load_whisper_model(deps: Dict[str, Any]) -> Any:
    """Carga el modelo una sola vez para ahorrar tiempo si hay varios audios."""
    key = f"{WHISPER_MODEL_SIZE}-{WHISPER_DEVICE}-{WHISPER_COMPUTE_TYPE}"
    if key not in WHISPER_MODEL_CACHE:
        log(f"Cargando modelo Whisper '{WHISPER_MODEL_SIZE}' en {WHISPER_DEVICE} ({WHISPER_COMPUTE_TYPE}).")
        log("La primera vez puede descargar el modelo. Café opcional, paciencia obligatoria.")
        WhisperModel = deps["WhisperModel"]
        WHISPER_MODEL_CACHE[key] = WhisperModel(
            WHISPER_MODEL_SIZE,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
        )
    return WHISPER_MODEL_CACHE[key]


def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Calcula un hash del archivo para identificar transcripciones cacheadas."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def transcribe_audio(
    audio_path: Path,
    deps: Dict[str, Any],
    cache_dir: Optional[Path] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Transcribe el audio completo y devuelve segmentos con tiempo.

    La versión v6 añade caché. Si el mismo audio ya fue transcrito con el
    mismo modelo, se reutiliza el JSON y el paso lento desaparece.
    """
    cache_path: Optional[Path] = None
    if USE_TRANSCRIPTION_CACHE and cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        log("Comprobando caché de transcripción...")
        audio_hash = file_sha256(audio_path)
        cache_name = f"{audio_hash}_{WHISPER_MODEL_SIZE}_{WHISPER_DEVICE}_{WHISPER_COMPUTE_TYPE}.json"
        cache_path = cache_dir / cache_name
        if cache_path.exists():
            log("Transcripción encontrada en caché. No se vuelve a transcribir.")
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            return data["segments"], data["meta"]

    model = load_whisper_model(deps)
    log(f"Transcribiendo: {audio_path.name}")
    log(
        "Modo rápido: "
        f"model={WHISPER_MODEL_SIZE}, beam_size={WHISPER_BEAM_SIZE}, "
        f"vad_filter={WHISPER_VAD_FILTER}."
    )

    segments_iter, info = model.transcribe(
        str(audio_path),
        language="en",
        vad_filter=WHISPER_VAD_FILTER,
        beam_size=WHISPER_BEAM_SIZE,
        best_of=WHISPER_BEST_OF,
        condition_on_previous_text=WHISPER_CONDITION_ON_PREVIOUS_TEXT,
    )

    segments: List[Dict[str, Any]] = []
    last_logged_minute = -1
    for seg in segments_iter:
        text = (seg.text or "").strip()
        if not text:
            continue
        start = float(seg.start)
        end = float(seg.end)
        segments.append({"start": start, "end": end, "text": text})

        current_minute = int(end // 60)
        if current_minute >= last_logged_minute + 2:
            last_logged_minute = current_minute
            log(f"Transcripción en curso... minuto {current_minute} aprox.")

    meta = {
        "language": getattr(info, "language", "en"),
        "language_probability": float(getattr(info, "language_probability", 0.0) or 0.0),
        "duration": float(getattr(info, "duration", 0.0) or 0.0),
        "model": WHISPER_MODEL_SIZE,
        "device": WHISPER_DEVICE,
        "compute_type": WHISPER_COMPUTE_TYPE,
    }

    if cache_path is not None:
        cache_path.write_text(
            json.dumps({"meta": meta, "segments": segments}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        log(f"Transcripción guardada en caché: {cache_path}")

    log(f"Transcripción completada: {len(segments)} segmentos, duración aproximada {seconds_to_timestamp(meta['duration'])}.")
    return segments, meta

def build_candidate_chunks(
    segments: List[Dict[str, Any]],
    min_duration: float,
    max_duration: float,
    target_duration: float,
) -> List[Dict[str, Any]]:
    """Agrupa segmentos de Whisper en posibles fragmentos de audio."""
    chunks: List[Dict[str, Any]] = []
    if not segments:
        return chunks

    for i in range(len(segments)):
        start = segments[i]["start"]
        texts = []
        end = start
        j = i
        while j < len(segments):
            possible_end = segments[j]["end"]
            duration = possible_end - start
            if duration > max_duration:
                break
            texts.append(segments[j]["text"])
            end = possible_end
            if duration >= target_duration:
                break
            j += 1

        duration = end - start
        text = " ".join(texts).strip()
        if min_duration <= duration <= max_duration and len(word_tokens(text)) >= 40:
            cwords = content_words(text)
            score = len(word_tokens(text)) + 1.5 * len(set(cwords)) - abs(duration - target_duration) * 2
            chunks.append({
                "start": start,
                "end": end,
                "duration": duration,
                "text": text,
                "score": score,
            })
    return chunks


def overlaps(a: Dict[str, Any], b: Dict[str, Any], gap: float = 8.0) -> bool:
    return not (a["end"] + gap <= b["start"] or b["end"] + gap <= a["start"])


def select_chunks(
    chunks: List[Dict[str, Any]],
    count: int,
    avoid: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Selecciona fragmentos buenos y evita solapamientos."""
    avoid = avoid or []
    shuffled = chunks[:]
    random.shuffle(shuffled)
    shuffled.sort(key=lambda c: c["score"], reverse=True)

    selected: List[Dict[str, Any]] = []
    for chunk in shuffled:
        if any(overlaps(chunk, a, gap=12) for a in avoid):
            continue
        if any(overlaps(chunk, s, gap=12) for s in selected):
            continue
        selected.append(chunk)
        if len(selected) == count:
            return selected

    # Plan B: si el audio es corto o muy segmentado, relajamos restricciones.
    for chunk in shuffled:
        if chunk not in selected:
            selected.append(chunk)
        if len(selected) == count:
            return selected

    return selected


def export_audio_clip(
    audio_path: Path,
    start_seconds: float,
    end_seconds: float,
    out_path: Path,
    ffmpeg_path: str,
) -> None:
    """Exporta un clip MP3 llamando directamente a FFmpeg.

    Esto evita depender de pydub/ffprobe. FFmpeg corta el audio por tiempo y
    genera un MP3 compatible con el navegador.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(1.0, float(end_seconds) - float(start_seconds))
    cmd = [
        ffmpeg_path,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, float(start_seconds)):.3f}",
        "-i",
        str(audio_path),
        "-t",
        f"{duration:.3f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "44100",
        "-b:a",
        "160k",
        str(out_path),
    ]
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"FFmpeg no pudo crear el clip {out_path.name}. "
            f"Revisa que el audio se pueda reproducir correctamente."
        ) from exc




# -----------------------------------------------------------------------------
# GENERACIÓN CON OPENAI, CON FALLBACK LOCAL
# -----------------------------------------------------------------------------


def get_openai_api_key() -> str:
    """Devuelve la API key escrita en el código o definida como variable de entorno."""
    return (OPENAI_API_KEY or os.environ.get("OPENAI_API_KEY") or "").strip()


def compact_for_prompt(text: str, max_chars: int = 4500) -> str:
    """Reduce texto largo para enviarlo a la API sin perder demasiado contexto."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit(" ", 1)[0] + " [...]"


def describe_openai_http_error(response: Any) -> Tuple[str, str, str, str]:
    """Extrae detalles útiles de errores HTTP de OpenAI para mostrarlos en consola."""
    status_code = getattr(response, "status_code", "?")
    error_type = "unknown"
    error_code = "unknown"
    message = "No se pudo leer el cuerpo de la respuesta."
    raw_preview = ""

    try:
        payload = response.json()
        err = payload.get("error", payload) if isinstance(payload, dict) else payload
        if isinstance(err, dict):
            message = str(err.get("message") or message)
            error_type = str(err.get("type") or error_type)
            error_code = str(err.get("code") or error_code)
        else:
            message = str(err)
    except Exception:
        try:
            raw_preview = str(getattr(response, "text", ""))[:700]
            if raw_preview:
                message = raw_preview
        except Exception:
            pass

    return str(status_code), error_type, error_code, message


def log_openai_error_diagnostics(response: Any) -> None:
    """Muestra diagnóstico claro cuando falla OpenAI, especialmente con 429."""
    status_code, error_type, error_code, message = describe_openai_http_error(response)
    log("OpenAI: la API respondió con error.")
    log(f"OpenAI diagnóstico: HTTP {status_code} | type={error_type} | code={error_code}")
    log(f"OpenAI mensaje: {message}")

    joined = f"{error_type} {error_code} {message}".lower()
    if status_code == "401":
        log("OpenAI pista: la API key parece incorrecta, revocada o pertenece a otro proyecto/organización.")
    elif status_code == "403":
        log("OpenAI pista: tu clave no tiene permisos para este modelo o proyecto.")
    elif status_code == "429" and "insufficient_quota" in joined:
        log("OpenAI pista: parece falta de cuota/saldo API o billing no activo. Revisa Billing, Credits y Project limits.")
    elif status_code == "429" and ("rate" in joined or "too many" in joined):
        log("OpenAI pista: parece límite temporal de peticiones/tokens. Espera unos minutos o reduce el tamaño del audio/extracto.")
    elif status_code == "429":
        log("OpenAI pista: 429 puede ser límite temporal o falta de cuota. Revisa el mensaje anterior y el panel de Billing/Limits.")
    elif status_code.startswith("5"):
        log("OpenAI pista: error temporal del servidor. El programa seguirá con generación local.")


def call_openai_json(system_prompt: str, user_prompt: str, deps: Dict[str, Any], max_tokens: int = 1800) -> Optional[Dict[str, Any]]:
    """Llama a OpenAI y espera un objeto JSON. Si falla, devuelve None."""
    if not USE_OPENAI_GENERATION:
        return None
    api_key = get_openai_api_key()
    if not api_key:
        log("OpenAI: API key no configurada. Se usa generación básica local.")
        return None

    requests = deps["requests"]
    payload = {
        "model": OPENAI_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.35,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_error = None
    for attempt in range(1, OPENAI_MAX_RETRIES + 1):
        try:
            log(f"OpenAI: generando material con {OPENAI_MODEL}... intento {attempt}/{OPENAI_MAX_RETRIES}")
            response = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=OPENAI_TIMEOUT_SECONDS,
            )

            if not response.ok:
                log_openai_error_diagnostics(response)
                status_code, error_type, error_code, message = describe_openai_http_error(response)
                last_error = f"HTTP {status_code} {error_type}/{error_code}: {message}"

                # Si parece rate limit temporal, hacemos un segundo intento con espera breve.
                # Si es cuota insuficiente, API key inválida o permisos, no sirve insistir.
                joined = f"{error_type} {error_code} {message}".lower()
                can_retry = (
                    status_code in {"408", "409", "429", "500", "502", "503", "504"}
                    and "insufficient_quota" not in joined
                    and status_code not in {"401", "403"}
                    and attempt < OPENAI_MAX_RETRIES
                )
                if can_retry:
                    wait_seconds = OPENAI_RETRY_BASE_SECONDS * attempt
                    log(f"OpenAI: reintentando en {wait_seconds} segundos...")
                    time.sleep(wait_seconds)
                    continue
                break

            data = response.json()
            usage = data.get("usage", {})
            if usage:
                log(
                    "OpenAI uso aproximado: "
                    f"input={usage.get('prompt_tokens', '?')} tokens, "
                    f"output={usage.get('completion_tokens', '?')} tokens, "
                    f"total={usage.get('total_tokens', '?')} tokens."
                )
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)

        except json.JSONDecodeError as exc:
            last_error = f"Respuesta JSON no válida: {exc}"
            log(f"OpenAI: respuesta recibida, pero no era JSON válido. {last_error}")
            break
        except requests.exceptions.Timeout as exc:
            last_error = f"Timeout: {exc}"
            log(f"OpenAI: timeout tras {OPENAI_TIMEOUT_SECONDS} segundos.")
            if attempt < OPENAI_MAX_RETRIES:
                wait_seconds = OPENAI_RETRY_BASE_SECONDS * attempt
                log(f"OpenAI: reintentando en {wait_seconds} segundos...")
                time.sleep(wait_seconds)
                continue
            break
        except requests.exceptions.RequestException as exc:
            last_error = str(exc)
            log(f"OpenAI: error de conexión o red. Detalle: {exc}")
            if attempt < OPENAI_MAX_RETRIES:
                wait_seconds = OPENAI_RETRY_BASE_SECONDS * attempt
                log(f"OpenAI: reintentando en {wait_seconds} segundos...")
                time.sleep(wait_seconds)
                continue
            break
        except Exception as exc:
            last_error = str(exc)
            log(f"OpenAI no disponible o respuesta no válida. Detalle: {exc}")
            break

    log(f"OpenAI: se usa generación básica local. Último detalle: {last_error}")
    return None


def clean_ai_option(text: Any, max_words: int = 18) -> str:
    """Limpia una opción generada por IA para que sea usable en PDF/HTML."""
    value = re.sub(r"\s+", " ", str(text or "")).strip(" \t\n\r-–—\"'")
    value = value.rstrip(".")
    value = truncate_words(value, max_words)
    return value[:1].upper() + value[1:] if value else ""


def unique_clean_list(values: Sequence[Any], max_words: int = 18) -> List[str]:
    """Limpia y elimina duplicados conservando el orden."""
    out: List[str] = []
    seen = set()
    for v in values:
        item = clean_ai_option(v, max_words=max_words)
        key = item.lower()
        if item and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def try_generate_ai_exercise_1_headlines(chunks: List[Dict[str, Any]], deps: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Genera summaries tipo EOI para el ejercicio 1."""
    extracts = []
    for i, chunk in enumerate(chunks, start=1):
        extracts.append(f"EXTRACT A{i}: {compact_for_prompt(chunk['text'], 1500)}")

    system_prompt = (
        "You are an experienced English listening exam writer for B2/C1 adult learners. "
        "Return only valid JSON. Do not include markdown."
    )
    user_prompt = (
        "Create a matching-headlines listening task. There are 5 audio extracts. "
        "For each extract, write one short content summary, not a literal sentence copied from the transcript. "
        "Then write 2 plausible extra summaries that do not match any extract. "
        "The summaries should sound like exam options: concise, natural, abstract enough to test comprehension, "
        "but still clearly match the main idea. Avoid direct quotations and avoid wording copied from the transcript. "
        "Use B2/C1 English. Each summary should be 7-14 words.\n\n"
        "Return exactly this JSON shape:\n"
        '{"items":[{"clip_id":"A1","summary":"..."}],"distractors":["...","..."]}\n\n'
        + "\n\n".join(extracts)
    )
    data = call_openai_json(system_prompt, user_prompt, deps, max_tokens=1200)
    if not data:
        return None

    items = data.get("items", [])
    distractors = unique_clean_list(data.get("distractors", []), max_words=14)
    summaries_by_id: Dict[str, str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        clip_id = str(item.get("clip_id", "")).strip().upper()
        summary = clean_ai_option(item.get("summary"), max_words=14)
        if re.fullmatch(r"A[1-5]", clip_id) and summary:
            summaries_by_id[clip_id] = summary

    if len(summaries_by_id) != 5 or len(distractors) != 2:
        log("OpenAI: ejercicio 1 no pasó validación. Se usa generación básica local.")
        return None

    all_options = unique_clean_list(list(summaries_by_id.values()) + distractors, max_words=14)
    if len(all_options) != 7:
        log("OpenAI: ejercicio 1 contiene opciones duplicadas. Se usa generación básica local.")
        return None

    return {"summaries_by_id": summaries_by_id, "distractors": distractors}


def try_generate_ai_multiple_choice(chunk_text: str, deps: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """Genera 10 preguntas de comprensión real para el ejercicio 2."""
    system_prompt = (
        "You are an experienced English listening exam writer for B2/C1 adult learners. "
        "Return only valid JSON. Do not include markdown."
    )
    user_prompt = (
        "Create a 10-question multiple-choice listening comprehension task from the transcript below. "
        "The questions must test real comprehension, not simple phrase spotting. Include a mix of: main idea, "
        "speaker attitude, implied meaning, reason/cause, consequence, contrast, purpose, and paraphrased details. "
        "Each question must have exactly 4 options, only one correct answer, and plausible distractors. "
        "Do not copy long phrases from the transcript. Do not use the repeated prompt 'Which idea is mentioned in the extract?'. "
        "Use clear B2/C1 English. Keep each option concise.\n\n"
        "Return exactly this JSON shape:\n"
        '{"questions":[{"prompt":"...","options":["A option","B option","C option","D option"],"answer":"exact option text","explanation":"brief reason"}]}\n\n'
        "TRANSCRIPT:\n" + compact_for_prompt(chunk_text, 9000)
    )
    data = call_openai_json(system_prompt, user_prompt, deps, max_tokens=3600)
    if not data:
        return None

    raw_questions = data.get("questions", [])
    questions: List[Dict[str, Any]] = []
    for q in raw_questions:
        if not isinstance(q, dict):
            continue
        prompt = re.sub(r"\s+", " ", str(q.get("prompt", "")).strip())
        options = unique_clean_list(q.get("options", []), max_words=22)
        answer = clean_ai_option(q.get("answer"), max_words=22)
        explanation = re.sub(r"\s+", " ", str(q.get("explanation", "")).strip())
        if len(options) != 4 or not prompt:
            continue
        answer_match = next((opt for opt in options if opt.lower() == answer.lower()), None)
        if not answer_match:
            continue
        questions.append({
            "number": len(questions) + 1,
            "prompt": prompt,
            "options": options,
            "answer": answer_match,
            "explanation": explanation,
        })
        if len(questions) == 10:
            break

    if len(questions) != 10:
        log("OpenAI: ejercicio 2 no pasó validación. Se usa generación básica local.")
        return None
    return questions


# -----------------------------------------------------------------------------
# GENERACIÓN DE EJERCICIOS
# -----------------------------------------------------------------------------


def generate_headline(text: str) -> str:
    """Genera un titular breve a partir del contenido del fragmento."""
    sentences = split_sentences(text)
    chosen = ""
    for s in sentences:
        words = word_tokens(s)
        if 7 <= len(words) <= 22:
            chosen = s
            break
    if not chosen:
        chosen = text

    chosen = re.sub(r"\b(you know|i mean|sort of|kind of)\b", "", chosen, flags=re.I)
    chosen = re.sub(r"\s+", " ", chosen).strip(" \t\n\r.,;:!?-–—\"'")
    chosen = truncate_words(chosen, 12)

    # Si queda demasiado genérico, usamos palabras clave.
    if len(chosen.split()) < 5:
        top = [w for w, _ in Counter(content_words(text)).most_common(4)]
        if top:
            chosen = "Key points about " + ", ".join(top[:3])
        else:
            chosen = "A short extract from the programme"

    # Estilo de titular: primera letra mayúscula, sin punto final.
    chosen = chosen[:1].upper() + chosen[1:]
    chosen = chosen.rstrip(".")
    return chosen


def build_exercise_1(
    chunks_1min: List[Dict[str, Any]],
    all_chunks_1min: List[Dict[str, Any]],
    clips_dir: Path,
    audio_path: Path,
    ffmpeg_path: str,
    deps: Dict[str, Any],
) -> Dict[str, Any]:
    """Ejercicio 1: unir 5 audios con 7 summaries/headlines."""
    clips = []

    ai_result = try_generate_ai_exercise_1_headlines(chunks_1min, deps)
    if ai_result:
        log("Ejercicio 1: usando summaries generados con OpenAI.")
    else:
        log("Ejercicio 1: usando generador básico local de headlines.")

    real_headlines = []
    for i, chunk in enumerate(chunks_1min, start=1):
        filename = f"exercise1_clip_{i}.mp3"
        export_audio_clip(audio_path, chunk["start"], chunk["end"], clips_dir / filename, ffmpeg_path)
        clip_id = f"A{i}"
        if ai_result:
            headline = ai_result["summaries_by_id"][clip_id]
        else:
            headline = generate_headline(chunk["text"])
        real_headlines.append(headline)
        clips.append({
            "id": clip_id,
            "filename": f"clips/{filename}",
            "start": chunk["start"],
            "end": chunk["end"],
            "duration": chunk["duration"],
            "headline": headline,
            "text": chunk["text"],
        })

    if ai_result:
        distractors = ai_result["distractors"]
    else:
        distractor_candidates = [
            c for c in all_chunks_1min
            if not any(overlaps(c, sel, gap=8) for sel in chunks_1min)
        ]
        random.shuffle(distractor_candidates)

        distractors: List[str] = []
        for c in distractor_candidates:
            h = generate_headline(c["text"])
            if h not in real_headlines and h not in distractors:
                distractors.append(h)
            if len(distractors) == 2:
                break

        while len(distractors) < 2:
            distractors.append(f"A different point not covered in the short extracts {len(distractors) + 1}")

    options = real_headlines + distractors
    random.shuffle(options)

    return {"clips": clips, "options": options, "distractors": distractors}


def simplify_statement(sentence: str, max_words: int = 18) -> str:
    sentence = re.sub(r"\s+", " ", sentence).strip()
    sentence = sentence.strip("\"'“”")
    sentence = truncate_words(sentence, max_words)
    return sentence.rstrip(".") + "."


def build_exercise_2(
    chunk: Dict[str, Any],
    all_text: str,
    clips_dir: Path,
    audio_path: Path,
    ffmpeg_path: str,
    deps: Dict[str, Any],
) -> Dict[str, Any]:
    """Ejercicio 2: 10 preguntas tipo test sobre un extracto de 2-3 minutos."""
    filename = "exercise2_extract.mp3"
    export_audio_clip(audio_path, chunk["start"], chunk["end"], clips_dir / filename, ffmpeg_path)

    ai_questions = try_generate_ai_multiple_choice(chunk["text"], deps)
    if ai_questions:
        log("Ejercicio 2: usando preguntas de comprensión generadas con OpenAI.")
        questions = ai_questions
    else:
        log("Ejercicio 2: usando generador básico local de preguntas.")
        clip_sentences = [simplify_statement(s) for s in split_sentences(chunk["text"])]
        clip_sentences = list(dict.fromkeys([s for s in clip_sentences if len(word_tokens(s)) >= 7]))

        outside_text = all_text.replace(chunk["text"], " ")
        distractor_pool = [simplify_statement(s) for s in split_sentences(outside_text)]
        distractor_pool = list(dict.fromkeys([
            s for s in distractor_pool
            if len(word_tokens(s)) >= 7 and s not in clip_sentences
        ]))

        if len(clip_sentences) < 10:
            extra = []
            for part in re.split(r"[,;:]\s+", chunk["text"]):
                if len(word_tokens(part)) >= 7:
                    extra.append(simplify_statement(part))
            clip_sentences = list(dict.fromkeys(clip_sentences + extra))

        random.shuffle(clip_sentences)
        selected_sentences = clip_sentences[:10]

        questions = []
        for i, correct in enumerate(selected_sentences, start=1):
            local_distractors = [d for d in distractor_pool if d != correct]
            random.shuffle(local_distractors)
            options = [correct] + local_distractors[:3]
            while len(options) < 4:
                options.append(f"The speaker gives another detail that is not stated in this extract {len(options)}.")
            random.shuffle(options)
            questions.append({
                "number": i,
                "prompt": "Which idea is mentioned in the extract?",
                "options": options,
                "answer": correct,
                "explanation": "Generated by the basic local fallback.",
            })

    return {
        "filename": f"clips/{filename}",
        "start": chunk["start"],
        "end": chunk["end"],
        "duration": chunk["duration"],
        "text": chunk["text"],
        "questions": questions,
    }


def find_gap_candidates(text: str) -> List[str]:
    """Busca palabras o pares de palabras adecuados para el ejercicio de huecos."""
    candidates: List[str] = []
    lower = text.lower()

    # Primero buscamos phrasal verbs frecuentes.
    for pv in sorted(COMMON_PHRASAL_VERBS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(pv)}\b", lower):
            candidates.append(pv)

    # Después añadimos palabras de contenido y pares de palabras.
    words = word_tokens(text)
    for i, w in enumerate(words):
        lw = w.lower().strip("'’-")
        if len(lw) >= 5 and lw not in STOPWORDS:
            candidates.append(w)
        if i < len(words) - 1:
            w2 = words[i + 1]
            phrase = f"{w} {w2}"
            clean = phrase.lower()
            parts = clean.split()
            if len(parts) == 2 and all(p not in STOPWORDS for p in parts) and any(len(p) >= 5 for p in parts):
                candidates.append(phrase)

    # Quitamos duplicados conservando orden.
    deduped = []
    seen = set()
    for c in candidates:
        key = c.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(c)
    return deduped


def replace_first_case_insensitive(text: str, phrase: str, replacement: str) -> Tuple[str, Optional[str]]:
    pattern = re.compile(rf"\b{re.escape(phrase)}\b", flags=re.IGNORECASE)
    match = pattern.search(text)
    if not match:
        return text, None
    real = match.group(0)
    text = text[:match.start()] + replacement + text[match.end():]
    return text, real


def build_exercise_3(
    chunk: Dict[str, Any],
    clips_dir: Path,
    audio_path: Path,
    ffmpeg_path: str,
) -> Dict[str, Any]:
    """Ejercicio 3: rellenar 8 huecos de máximo dos palabras seguidas."""
    filename = "exercise3_extract.mp3"
    export_audio_clip(audio_path, chunk["start"], chunk["end"], clips_dir / filename, ffmpeg_path)

    text = re.sub(r"\s+", " ", chunk["text"]).strip()
    candidates = find_gap_candidates(text)
    random.shuffle(candidates)

    gapped_text = text
    answers = []
    gap_number = 1

    for candidate in candidates:
        if gap_number > 8:
            break
        # Máximo dos palabras seguidas.
        if len(word_tokens(candidate)) > 2:
            continue
        placeholder = f"[[GAP_{gap_number}]]"
        new_text, real_answer = replace_first_case_insensitive(gapped_text, candidate, placeholder)
        if real_answer:
            gapped_text = new_text
            answers.append({"number": gap_number, "answer": real_answer})
            gap_number += 1

    # Si no hay suficientes huecos por algún motivo, añadimos huecos sencillos.
    if len(answers) < 8:
        for w in content_words(gapped_text):
            if len(answers) >= 8:
                break
            placeholder = f"[[GAP_{len(answers) + 1}]]"
            new_text, real_answer = replace_first_case_insensitive(gapped_text, w, placeholder)
            if real_answer:
                gapped_text = new_text
                answers.append({"number": len(answers) + 1, "answer": real_answer})

    # Normalizamos numeración por seguridad: siempre 1, 2, 3... sin saltos.
    old_answers = list(answers)
    for new_number, ans in enumerate(old_answers, start=1):
        old_number = ans["number"]
        if old_number != new_number:
            gapped_text = gapped_text.replace(f"[[GAP_{old_number}]]", f"[[GAP_{new_number}]]")
        ans["number"] = new_number
    answers = old_answers[:8]

    return {
        "filename": f"clips/{filename}",
        "start": chunk["start"],
        "end": chunk["end"],
        "duration": chunk["duration"],
        "original_text": text,
        "gapped_text": gapped_text,
        "answers": answers,
    }


# -----------------------------------------------------------------------------
# PDF
# -----------------------------------------------------------------------------


def register_pdf_font(pdf_deps: Dict[str, Any]) -> str:
    """Intenta usar una fuente Unicode para que los PDF admitan caracteres raros."""
    pdfmetrics = pdf_deps["pdfmetrics"]
    TTFont = pdf_deps["TTFont"]
    font_name = "AppFont"
    try:
        # Si ya está registrada, no hacemos nada.
        pdfmetrics.getFont(font_name)
        return font_name
    except Exception:
        pass

    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    ]
    for font_path in candidates:
        if font_path.exists():
            try:
                pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
                return font_name
            except Exception:
                continue

    # Si no encontramos fuente, usamos Helvetica. Puede fallar con algunos emojis/símbolos.
    return "Helvetica"


def make_pdf_styles(pdf_deps: Dict[str, Any]) -> Dict[str, Any]:
    styles = pdf_deps["getSampleStyleSheet"]()
    ParagraphStyle = pdf_deps["ParagraphStyle"]
    TA_CENTER = pdf_deps["TA_CENTER"]
    font_name = register_pdf_font(pdf_deps)

    styles.add(ParagraphStyle(
        name="TitleCustom",
        parent=styles["Title"],
        fontName=font_name,
        alignment=TA_CENTER,
        fontSize=18,
        leading=22,
        spaceAfter=14,
    ))
    styles.add(ParagraphStyle(
        name="HeadingCustom",
        parent=styles["Heading2"],
        fontName=font_name,
        fontSize=13,
        leading=16,
        spaceBefore=10,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="BodyCustom",
        parent=styles["BodyText"],
        fontName=font_name,
        fontSize=9.5,
        leading=13,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="SmallCustom",
        parent=styles["BodyText"],
        fontName=font_name,
        fontSize=8,
        leading=10,
        spaceAfter=4,
    ))
    return styles


def para(text: str, style: Any, pdf_deps: Dict[str, Any]) -> Any:
    Paragraph = pdf_deps["Paragraph"]
    safe = _html.escape(text).replace("\n", "<br/>")
    return Paragraph(safe, style)


def create_exercises_pdf(out_path: Path, title: str, ex1: Dict[str, Any], ex2: Dict[str, Any], ex3: Dict[str, Any], deps: Dict[str, Any]) -> None:
    pdf_deps = deps["pdf"]
    SimpleDocTemplate = pdf_deps["SimpleDocTemplate"]
    Spacer = pdf_deps["Spacer"]
    cm = pdf_deps["cm"]
    A4 = pdf_deps["A4"]
    styles = make_pdf_styles(pdf_deps)

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=1.5 * cm, leftMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    story = []
    story.append(para(title, styles["TitleCustom"], pdf_deps))
    story.append(para("Listening exercises generated automatically from the selected audio.", styles["BodyCustom"], pdf_deps))

    story.append(para("Exercise 1 — Match the headlines with the extracts", styles["HeadingCustom"], pdf_deps))
    story.append(para("You will hear five short extracts twice. Match each extract with one headline. There are two extra headlines you do not need.", styles["BodyCustom"], pdf_deps))
    options_lines = [f"{chr(65+i)}. {opt}" for i, opt in enumerate(ex1["options"])]
    story.append(para("Options:\n" + "\n".join(options_lines), styles["BodyCustom"], pdf_deps))
    clips_lines = [f"Extract {c['id']}: {seconds_to_timestamp(c['duration'])}" for c in ex1["clips"]]
    story.append(para("Extracts:\n" + "\n".join(clips_lines), styles["BodyCustom"], pdf_deps))

    story.append(Spacer(1, 8))
    story.append(para("Exercise 2 — Multiple choice", styles["HeadingCustom"], pdf_deps))
    story.append(para("Listen to the 2–3 minute extract and choose the correct option for each question.", styles["BodyCustom"], pdf_deps))
    for q in ex2["questions"]:
        lines = [f"{q['number']}. {q['prompt']}"]
        for i, opt in enumerate(q["options"]):
            lines.append(f"   {chr(65+i)}. {opt}")
        story.append(para("\n".join(lines), styles["BodyCustom"], pdf_deps))

    story.append(Spacer(1, 8))
    story.append(para("Exercise 3 — Fill in the gaps", styles["HeadingCustom"], pdf_deps))
    story.append(para("Listen to the extract and complete the eight gaps. Each answer has a maximum of two words.", styles["BodyCustom"], pdf_deps))
    gapped = ex3["gapped_text"]
    for ans in ex3["answers"]:
        gapped = gapped.replace(f"[[GAP_{ans['number']}]]", f"____({ans['number']})____")
    story.append(para(gapped, styles["BodyCustom"], pdf_deps))

    doc.build(story)
    log(f"PDF creado: {out_path}")


def create_answer_key_pdf(out_path: Path, title: str, ex1: Dict[str, Any], ex2: Dict[str, Any], ex3: Dict[str, Any], deps: Dict[str, Any]) -> None:
    pdf_deps = deps["pdf"]
    SimpleDocTemplate = pdf_deps["SimpleDocTemplate"]
    Spacer = pdf_deps["Spacer"]
    cm = pdf_deps["cm"]
    A4 = pdf_deps["A4"]
    styles = make_pdf_styles(pdf_deps)

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=1.5 * cm, leftMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    story = []
    story.append(para(title + " — Answer key", styles["TitleCustom"], pdf_deps))

    story.append(para("Exercise 1", styles["HeadingCustom"], pdf_deps))
    lines = []
    for clip in ex1["clips"]:
        option_letter = chr(65 + ex1["options"].index(clip["headline"]))
        lines.append(f"{clip['id']} → {option_letter}. {clip['headline']}")
    lines.append("Extra headlines: " + "; ".join(ex1["distractors"]))
    story.append(para("\n".join(lines), styles["BodyCustom"], pdf_deps))

    story.append(Spacer(1, 8))
    story.append(para("Exercise 2", styles["HeadingCustom"], pdf_deps))
    lines = []
    for q in ex2["questions"]:
        option_letter = chr(65 + q["options"].index(q["answer"]))
        explanation = q.get("explanation")
        if explanation:
            lines.append(f"{q['number']}. {option_letter} — {q['answer']}  Reason: {explanation}")
        else:
            lines.append(f"{q['number']}. {option_letter} — {q['answer']}")
    story.append(para("\n".join(lines), styles["BodyCustom"], pdf_deps))

    story.append(Spacer(1, 8))
    story.append(para("Exercise 3", styles["HeadingCustom"], pdf_deps))
    lines = [f"{a['number']}. {a['answer']}" for a in ex3["answers"]]
    story.append(para("\n".join(lines), styles["BodyCustom"], pdf_deps))

    doc.build(story)
    log(f"PDF creado: {out_path}")


def normalize_transcript_text(text: str) -> str:
    """Limpia espacios para que el transcript sea cómodo de leer."""
    text = re.sub(r"\s+", " ", text).strip()
    # Pequeño retoque visual: evita espacios antes de signos de puntuación.
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text


def group_segments_by_minute(segments: List[Dict[str, Any]], block_seconds: int = 60) -> List[Dict[str, Any]]:
    """Agrupa segmentos de Whisper en bloques de lectura, normalmente de un minuto.

    Whisper devuelve muchos segmentos cortos. Para el PDF limpio es mucho más
    agradable juntar esos fragmentos en párrafos de aproximadamente un minuto,
    manteniendo una referencia temporal sin llenar la página de timestamps.
    """
    groups: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    for seg in segments:
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", start))
        block_start = int(start // block_seconds) * block_seconds
        block_end = block_start + block_seconds

        if current is None or current["block_start"] != block_start:
            if current is not None:
                current["text"] = normalize_transcript_text(" ".join(current["parts"]))
                groups.append(current)
            current = {
                "block_start": block_start,
                "block_end": block_end,
                "actual_end": end,
                "parts": [str(seg.get("text", "")).strip()],
            }
        else:
            current["actual_end"] = max(float(current.get("actual_end", end)), end)
            current["parts"].append(str(seg.get("text", "")).strip())

    if current is not None:
        current["text"] = normalize_transcript_text(" ".join(current["parts"]))
        groups.append(current)

    return groups


def create_transcript_pdf(out_path: Path, title: str, segments: List[Dict[str, Any]], deps: Dict[str, Any]) -> None:
    """Crea el PDF limpio del transcript, pensado para lectura e impresión."""
    pdf_deps = deps["pdf"]
    SimpleDocTemplate = pdf_deps["SimpleDocTemplate"]
    Spacer = pdf_deps["Spacer"]
    cm = pdf_deps["cm"]
    A4 = pdf_deps["A4"]
    styles = make_pdf_styles(pdf_deps)

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=1.5 * cm, leftMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    story = [para(title + " — Full transcript", styles["TitleCustom"], pdf_deps)]
    story.append(para(
        "Clean reading version. Timestamps are grouped approximately every minute to make the transcript easier to read.",
        styles["BodyCustom"],
        pdf_deps,
    ))
    story.append(Spacer(1, 8))

    for group in group_segments_by_minute(segments, block_seconds=60):
        time_line = f"{seconds_to_timestamp(group['block_start'])} - {seconds_to_timestamp(group['actual_end'])}"
        story.append(para(time_line, styles["HeadingCustom"], pdf_deps))
        story.append(para(group["text"], styles["BodyCustom"], pdf_deps))

    doc.build(story)
    log(f"PDF creado: {out_path}")


def create_transcript_with_timestamps_pdf(out_path: Path, title: str, segments: List[Dict[str, Any]], deps: Dict[str, Any]) -> None:
    """Crea un PDF técnico con todos los segmentos y sus marcas de tiempo."""
    pdf_deps = deps["pdf"]
    SimpleDocTemplate = pdf_deps["SimpleDocTemplate"]
    cm = pdf_deps["cm"]
    A4 = pdf_deps["A4"]
    styles = make_pdf_styles(pdf_deps)

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=1.5 * cm, leftMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    story = [para(title + " — Full transcript with timestamps", styles["TitleCustom"], pdf_deps)]

    for seg in segments:
        line = f"[{seconds_to_timestamp(seg['start'])}–{seconds_to_timestamp(seg['end'])}] {seg['text']}"
        story.append(para(line, styles["SmallCustom"], pdf_deps))

    doc.build(story)
    log(f"PDF creado: {out_path}")


# -----------------------------------------------------------------------------
# HTML INTERACTIVO
# -----------------------------------------------------------------------------


def make_ex3_html_text(gapped_text: str, answers: List[Dict[str, Any]]) -> str:
    safe = _html.escape(gapped_text)
    for ans in answers:
        n = ans["number"]
        answer_safe = _html.escape(ans["answer"])
        input_html = (
            f'<span class="gap-block"><strong>{n}</strong> '
            f'<input class="gap-input" data-answer="{answer_safe}" placeholder="gap {n}"></span>'
        )
        safe = safe.replace(f"[[GAP_{n}]]", input_html)
    return safe


def create_index_html(out_path: Path, title: str, ex1: Dict[str, Any], ex2: Dict[str, Any], ex3: Dict[str, Any], meta: Dict[str, Any]) -> None:
    """Crea una página HTML local con ejercicios y autocorrección."""
    ex1_options_html = []
    for i, opt in enumerate(ex1["options"]):
        letter = chr(65 + i)
        ex1_options_html.append(f"<li><strong>{letter}</strong>. {_html.escape(opt)}</li>")

    ex1_clips_html = []
    for clip in ex1["clips"]:
        options_select = ['<option value="">-- choose headline --</option>']
        for opt in ex1["options"]:
            options_select.append(f'<option value="{_html.escape(opt)}">{_html.escape(opt)}</option>')
        ex1_clips_html.append(f"""
        <div class="card clip-card">
            <h3>Extract {clip['id']} <span class="muted">({seconds_to_timestamp(clip['duration'])})</span></h3>
            <audio class="e1-audio" controls src="{_html.escape(clip['filename'])}"></audio>
            <label>Headline:</label>
            <select class="headline-select" data-answer="{_html.escape(clip['headline'])}">{''.join(options_select)}</select>
            <span class="result"></span>
        </div>
        """)

    ex2_questions_html = []
    for q in ex2["questions"]:
        options = []
        for j, opt in enumerate(q["options"]):
            letter = chr(65 + j)
            options.append(f"""
            <label class="option-line">
                <input type="radio" name="q{q['number']}" value="{_html.escape(opt)}" data-answer="{_html.escape(q['answer'])}">
                <strong>{letter}.</strong> {_html.escape(opt)}
            </label>
            """)
        ex2_questions_html.append(f"""
        <div class="question card">
            <p><strong>{q['number']}.</strong> {_html.escape(q['prompt'])}</p>
            {''.join(options)}
            <span class="result"></span>
        </div>
        """)

    ex3_html_text = make_ex3_html_text(ex3["gapped_text"], ex3["answers"])

    data_json = json.dumps({
        "ex1Answers": {clip["id"]: clip["headline"] for clip in ex1["clips"]},
        "ex2Answers": {str(q["number"]): q["answer"] for q in ex2["questions"]},
        "ex3Answers": {str(a["number"]): a["answer"] for a in ex3["answers"]},
    })

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_html.escape(title)}</title>
<style>
    :root {{
        --bg: #f6f7fb;
        --card: #ffffff;
        --text: #1f2937;
        --muted: #6b7280;
        --border: #d1d5db;
        --ok: #0f766e;
        --bad: #b91c1c;
        --accent: #2563eb;
    }}
    body {{
        margin: 0;
        font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        background: var(--bg);
        color: var(--text);
        line-height: 1.5;
    }}
    header {{
        background: #111827;
        color: white;
        padding: 28px 36px;
    }}
    main {{
        max-width: 1050px;
        margin: 0 auto;
        padding: 26px;
    }}
    h1 {{ margin: 0 0 8px; }}
    h2 {{ margin-top: 34px; }}
    .muted {{ color: var(--muted); font-size: 0.92em; }}
    .card {{
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 14px;
        padding: 18px;
        margin: 14px 0;
        box-shadow: 0 1px 3px rgba(0,0,0,0.06);
    }}
    audio {{ width: 100%; margin: 8px 0 12px; }}
    select, input[type="text"], .gap-input {{
        padding: 8px 10px;
        border-radius: 9px;
        border: 1px solid var(--border);
        font-size: 1rem;
    }}
    select {{ width: 100%; margin-top: 6px; }}
    button, .download-button {{
        display: inline-block;
        border: 0;
        border-radius: 10px;
        background: var(--accent);
        color: white;
        padding: 10px 14px;
        cursor: pointer;
        font-weight: 650;
        text-decoration: none;
        margin: 4px 6px 4px 0;
    }}
    button.secondary {{ background: #374151; }}
    .option-line {{ display: block; margin: 8px 0; }}
    .result {{ display: inline-block; margin-top: 8px; font-weight: 700; }}
    .ok {{ color: var(--ok); }}
    .bad {{ color: var(--bad); }}
    .downloads {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .gap-text {{ font-size: 1.04rem; }}
    .gap-block {{
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 2px 4px;
        background: #eef2ff;
        border-radius: 8px;
    }}
    .gap-input {{ width: 140px; }}
    .score-box {{
        background: #ecfeff;
        border: 1px solid #67e8f9;
        border-radius: 12px;
        padding: 12px;
        margin-top: 12px;
        font-weight: 700;
    }}
    ol.headlines li {{ margin: 8px 0; }}
</style>
</head>
<body>
<header>
    <h1>{_html.escape(title)}</h1>
    <p>Generated automatically · Audio duration: {seconds_to_timestamp(float(meta.get('duration', 0)))} · Language: {_html.escape(str(meta.get('language', 'en')))}</p>
</header>
<main>
    <section class="card">
        <h2>Downloads</h2>
        <p class="muted">Los PDF ya están generados en la carpeta de salida. Los botones solo los descargan/abren.</p>
        <div class="downloads">
            <a class="download-button" href="exercises.pdf" download>Download exercises PDF</a>
            <a class="download-button" href="answer_key.pdf" download>Download answer key PDF</a>
            <a class="download-button" href="full_transcript.pdf" download>Download clean transcript PDF</a>
            <a class="download-button" href="full_transcript_with_timestamps.pdf" download>Download timestamped transcript PDF</a>
        </div>
    </section>

    <section>
        <h2>Exercise 1 — Match the headlines with the extracts</h2>
        <div class="card">
            <p>You will hear five extracts twice. Match each extract with one headline. There are two extra headlines.</p>
            <button onclick="playExercise1Twice()">Play the 5 extracts twice</button>
            <button class="secondary" onclick="stopAllAudio()">Stop audio</button>
            <ol class="headlines">
                {''.join(ex1_options_html)}
            </ol>
        </div>
        {''.join(ex1_clips_html)}
        <button onclick="checkExercise1()">Check exercise 1</button>
        <div id="score1" class="score-box" style="display:none"></div>
    </section>

    <section>
        <h2>Exercise 2 — Multiple choice</h2>
        <div class="card">
            <p>Listen to the extract and answer the questions.</p>
            <audio controls src="{_html.escape(ex2['filename'])}"></audio>
        </div>
        {''.join(ex2_questions_html)}
        <button onclick="checkExercise2()">Check exercise 2</button>
        <div id="score2" class="score-box" style="display:none"></div>
    </section>

    <section>
        <h2>Exercise 3 — Fill in the gaps</h2>
        <div class="card">
            <p>Listen and complete the gaps. Each answer has a maximum of two words.</p>
            <audio controls src="{_html.escape(ex3['filename'])}"></audio>
        </div>
        <div class="card gap-text">{ex3_html_text}</div>
        <button onclick="checkExercise3()">Check exercise 3</button>
        <div id="score3" class="score-box" style="display:none"></div>
    </section>
</main>
<script>
const DATA = {data_json};
let currentAudio = null;
let stopRequested = false;

function stopAllAudio() {{
    stopRequested = true;
    document.querySelectorAll('audio').forEach(a => {{
        a.pause();
        a.currentTime = 0;
    }});
}}

function playOne(audio) {{
    return new Promise(resolve => {{
        currentAudio = audio;
        audio.currentTime = 0;
        audio.onended = () => resolve();
        audio.onerror = () => resolve();
        audio.play().catch(() => resolve());
    }});
}}

async function playExercise1Twice() {{
    stopRequested = false;
    const audios = Array.from(document.querySelectorAll('.e1-audio'));
    for (let round = 0; round < 2; round++) {{
        for (const audio of audios) {{
            if (stopRequested) return;
            await playOne(audio);
            await new Promise(r => setTimeout(r, 800));
        }}
    }}
}}

function normalizeAnswer(s) {{
    return (s || '').toLowerCase().trim().replace(/[.,!?;:"'“”]/g, '').replace(/\\s+/g, ' ');
}}

function mark(el, ok, correctText='') {{
    el.classList.remove('ok', 'bad');
    el.classList.add(ok ? 'ok' : 'bad');
    el.textContent = ok ? '✓ Correct' : '✗ Correct answer: ' + correctText;
}}

function checkExercise1() {{
    let score = 0;
    const selects = document.querySelectorAll('.headline-select');
    selects.forEach(sel => {{
        const ok = sel.value === sel.dataset.answer;
        if (ok) score++;
        mark(sel.parentElement.querySelector('.result'), ok, sel.dataset.answer);
    }});
    const box = document.getElementById('score1');
    box.style.display = 'block';
    box.textContent = `Exercise 1 score: ${{score}} / ${{selects.length}}`;
}}

function checkExercise2() {{
    let score = 0;
    const questions = document.querySelectorAll('.question');
    questions.forEach(q => {{
        const checked = q.querySelector('input[type="radio"]:checked');
        const first = q.querySelector('input[type="radio"]');
        const correct = first ? first.dataset.answer : '';
        const ok = checked && checked.value === correct;
        if (ok) score++;
        mark(q.querySelector('.result'), ok, correct);
    }});
    const box = document.getElementById('score2');
    box.style.display = 'block';
    box.textContent = `Exercise 2 score: ${{score}} / ${{questions.length}}`;
}}

function checkExercise3() {{
    let score = 0;
    const inputs = document.querySelectorAll('.gap-input');
    inputs.forEach(input => {{
        const ok = normalizeAnswer(input.value) === normalizeAnswer(input.dataset.answer);
        if (ok) score++;
        input.style.borderColor = ok ? '#0f766e' : '#b91c1c';
        input.title = ok ? 'Correct' : 'Correct answer: ' + input.dataset.answer;
    }});
    const box = document.getElementById('score3');
    box.style.display = 'block';
    box.textContent = `Exercise 3 score: ${{score}} / ${{inputs.length}}. Hover over wrong gaps to see the answer.`;
}}
</script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    log(f"HTML creado: {out_path}")


# -----------------------------------------------------------------------------
# SERVIDOR WEB LOCAL PARA MOSTRAR RESULTADOS
# -----------------------------------------------------------------------------


def get_lan_ip_addresses() -> List[str]:
    """Devuelve posibles IPs locales útiles para abrir la web desde un iPad.

    No usa servicios externos. Primero pregunta al sistema qué IP usaría para
    salir a internet y después añade IPs detectadas por hostname como respaldo.
    """
    import socket

    ips: List[str] = []

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass

    try:
        host = socket.gethostname()
        for item in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = item[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass

    return ips


def open_results_in_browser(out_dir: Path) -> None:
    """Abre la interfaz de resultados solo en el navegador local del equipo.

    v11 elimina acceso LAN/iPad/remoto. El servidor escucha únicamente en
    127.0.0.1 para evitar problemas de firewall y exposición de red.
    """
    import functools
    import http.server

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out_dir))

    try:
        server = ThreadingHTTPServer((LOCAL_ONLY_BIND_HOST, 0), handler)
    except OSError as exc:
        raise RuntimeError(f"No se pudo abrir el servidor web local: {exc}") from exc

    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    WEB_SERVERS.append(server)

    local_url = f"http://127.0.0.1:{port}/index.html"
    webbrowser.open(local_url)
    log(f"Interfaz web local abierta en el navegador: {local_url}")
    log("Modo v11: acceso solo desde este equipo. No se publica en Wi-Fi ni acceso remoto.")


def shutdown_web_servers() -> None:
    """Cierra servidores web locales abiertos durante la ejecución."""
    for server in WEB_SERVERS:
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
    WEB_SERVERS.clear()


# -----------------------------------------------------------------------------
# PROCESAMIENTO PRINCIPAL DE CADA AUDIO
# -----------------------------------------------------------------------------


def save_transcript_txt(out_path: Path, segments: List[Dict[str, Any]]) -> None:
    """Guarda el transcript técnico, con una línea por segmento de Whisper."""
    lines = [f"[{seconds_to_timestamp(s['start'])}–{seconds_to_timestamp(s['end'])}] {s['text']}" for s in segments]
    out_path.write_text("\n".join(lines), encoding="utf-8")


def save_clean_transcript_txt(out_path: Path, segments: List[Dict[str, Any]]) -> None:
    """Guarda el transcript limpio en texto plano, agrupado por minuto."""
    lines: List[str] = []
    for group in group_segments_by_minute(segments, block_seconds=60):
        lines.append(f"{seconds_to_timestamp(group['block_start'])} - {seconds_to_timestamp(group['actual_end'])}")
        lines.append("")
        lines.append(group["text"])
        lines.append("")
    out_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def process_audio_file(job: AudioJob, deps: Dict[str, Any], ffmpeg_path: str) -> Path:
    """Procesa un audio y crea todos los resultados en una carpeta."""
    if RANDOM_SEED is not None:
        random.seed(RANDOM_SEED)
    else:
        random.seed()

    audio_path = job.path
    safe_title = sanitize_filename(job.display_title or audio_path.stem)
    base_dir = output_base_for_group(job.output_group or safe_title)
    timestamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = base_dir / f"{safe_title}_{timestamp}"
    clips_dir = out_dir / "clips"
    cache_dir = base_dir / "_transcription_cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    log("=" * 72)
    log(f"Procesando audio: {audio_path}")
    log(f"Carpeta principal en Escritorio: {base_dir}")
    log(f"Carpeta de salida: {out_dir}")

    segments, meta = transcribe_audio(audio_path, deps, cache_dir=cache_dir)
    if len(segments) < 20:
        raise RuntimeError(
            "La transcripción tiene muy pocos segmentos. Es posible que el audio esté vacío, "
            "no sea en inglés o Whisper no haya podido interpretarlo."
        )

    transcript_json = out_dir / "transcript_segments.json"
    transcript_json.write_text(json.dumps({"meta": meta, "segments": segments}, indent=2, ensure_ascii=False), encoding="utf-8")
    save_transcript_txt(out_dir / "full_transcript.txt", segments)
    save_transcript_txt(out_dir / "full_transcript_with_timestamps.txt", segments)
    save_clean_transcript_txt(out_dir / "full_transcript_clean.txt", segments)

    all_text = " ".join(s["text"] for s in segments)

    log("Buscando fragmentos adecuados para los ejercicios...")
    chunks_1min = build_candidate_chunks(segments, min_duration=28, max_duration=60, target_duration=48)
    chunks_2_3min = build_candidate_chunks(segments, min_duration=120, max_duration=180, target_duration=150)

    if len(chunks_1min) < 5:
        raise RuntimeError("No se han encontrado suficientes fragmentos de menos de 1 minuto para el ejercicio 1.")
    if len(chunks_2_3min) < 2:
        raise RuntimeError("No se han encontrado suficientes fragmentos de 2–3 minutos para los ejercicios 2 y 3.")

    ex1_chunks = select_chunks(chunks_1min, 5)
    ex2_chunk = select_chunks(chunks_2_3min, 1, avoid=ex1_chunks)[0]
    ex3_chunk = select_chunks(chunks_2_3min, 1, avoid=ex1_chunks + [ex2_chunk])[0]

    log("Cortando clips con FFmpeg y generando ejercicio 1...")
    ex1 = build_exercise_1(ex1_chunks, chunks_1min, clips_dir, audio_path, ffmpeg_path, deps)

    log("Generando ejercicio 2...")
    ex2 = build_exercise_2(ex2_chunk, all_text, clips_dir, audio_path, ffmpeg_path, deps)

    log("Generando ejercicio 3...")
    ex3 = build_exercise_3(ex3_chunk, clips_dir, audio_path, ffmpeg_path)

    title = f"Listening practice — {safe_title}"

    log("Creando PDF de ejercicios...")
    create_exercises_pdf(out_dir / "exercises.pdf", title, ex1, ex2, ex3, deps)

    log("Creando PDF de soluciones...")
    create_answer_key_pdf(out_dir / "answer_key.pdf", title, ex1, ex2, ex3, deps)

    log("Creando PDF limpio con transcript completo...")
    create_transcript_pdf(out_dir / "full_transcript.pdf", title, segments, deps)

    log("Creando PDF técnico con timestamps detallados...")
    create_transcript_with_timestamps_pdf(out_dir / "full_transcript_with_timestamps.pdf", title, segments, deps)

    # Guardamos también la estructura de ejercicios por si quieres revisarla o usarla en otra app.
    (out_dir / "exercise_data.json").write_text(
        json.dumps({"exercise1": ex1, "exercise2": ex2, "exercise3": ex3, "meta": meta}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    log("Creando página HTML interactiva...")
    create_index_html(out_dir / "index.html", title, ex1, ex2, ex3, meta)

    log("Abriendo interfaz web local en el navegador...")
    open_results_in_browser(out_dir)
    log(f"Resultado listo: {(out_dir / 'index.html').resolve()}")
    return out_dir


# -----------------------------------------------------------------------------
# MAIN
# -----------------------------------------------------------------------------


def main() -> None:
    check_python_version()

    desktop = get_desktop_dir()
    log(f"Iniciando {APP_NAME}")
    log(f"Python: {sys.version.split()[0]}")
    log(f"Carpeta de trabajo: {Path.cwd()}")
    log(f"Escritorio detectado: {desktop}")
    log("Avisos habituales de Hugging Face en Windows silenciados: symlinks/token.")

    ensure_packages()
    deps = import_runtime_dependencies()
    ffmpeg_path = configure_ffmpeg(deps)

    while True:
        sources = choose_sources_with_tkinter()
        if not sources:
            log("Operación cancelada por el usuario.")
            return

        audio_jobs: List[AudioJob] = []
        had_source_errors = False
        for source in sources:
            try:
                resolved = resolve_source_to_audio_file(source, deps, ffmpeg_path)
                audio_jobs.extend(resolved)
            except SourceUnavailableError as e:
                had_source_errors = True
                log(f"Fuente no disponible ({source.kind}): {e}")
                show_error_message_gui("Audio no disponible", str(e))
            except Exception as e:
                had_source_errors = True
                message = explain_download_error(e)
                log(f"ERROR al resolver fuente {source.kind}: {e}")
                traceback.print_exc()
                show_error_message_gui("No se pudo preparar la fuente", message)

        if audio_jobs:
            break

        if had_source_errors:
            log("No se pudo obtener ningún audio. Volviendo al selector de fuentes...")
            continue

        log("No se encontró ningún audio para procesar.")
        return

    output_dirs: List[Path] = []
    for job in audio_jobs:
        try:
            output_dirs.append(process_audio_file(job, deps, ffmpeg_path))
        except Exception as e:
            log(f"ERROR procesando {job.path}: {e}")
            traceback.print_exc()
            show_error_message_gui(
                "Error procesando audio",
                "El audio se obtuvo correctamente, pero falló durante el procesamiento.\n\n"
                f"Detalle técnico: {str(e)[:700]}"
            )

    if output_dirs:
        log("=" * 72)
        log("Proceso terminado. Carpetas generadas:")
        for d in output_dirs:
            log(f"- {d.resolve()}")
    else:
        log("No se pudo generar ningún resultado.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Proceso interrumpido por el usuario.")
    except Exception as exc:
        log(f"ERROR GENERAL: {exc}")
        traceback.print_exc()
    finally:
        print("\nPulsa INTRO para cerrar la consola...")
        try:
            input()
        except EOFError:
            pass
        shutdown_web_servers()


# -----------------------------------------------------------------------------
# IDEAS DE MEJORA
# -----------------------------------------------------------------------------
# 1) Mejor generación de preguntas:
#    Ahora las preguntas se crean con reglas automáticas para que el script funcione
#    sin depender de servicios externos. La calidad puede mejorar muchísimo usando
#    un modelo de lenguaje local o una API de IA para crear preguntas tipo EOI más
#    naturales: inferencia, intención del hablante, idea principal, detalle concreto, etc.
#
# 2) Exportación para Moodle/Google Forms:
#    Se puede añadir una salida CSV o GIFT para importar los ejercicios en una plataforma.
#
# 3) Niveles B1/B2/C1:
#    Se puede añadir un selector de nivel y ajustar longitud de textos, dificultad de
#    distractores, velocidad y tipo de pregunta.
#
# 4) Subtítulos ocultos:
#    Ya se genera el transcript. Se podría crear un botón para mostrar/ocultar el texto
#    tras completar el ejercicio.
#
# 5) Detección de voces/diarización:
#    Si el podcast tiene varios hablantes, se podría añadir diarización para indicar
#    Speaker 1 / Speaker 2 y crear preguntas más precisas.
