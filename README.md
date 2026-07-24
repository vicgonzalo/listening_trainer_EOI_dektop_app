# Listening EOI Trainer v11 - Build Kit

Este kit genera ejecutables para Windows y macOS usando PyInstaller en modo `onedir`.

## Cambios v11

- Mantiene la lógica de generación de ejercicios de la v10.
- Elimina el acceso iPad/LAN/remoto: la interfaz se abre solo en el navegador del mismo equipo.
- Mantiene las mejoras de compatibilidad de macOS.
- Añade logs de consola más detallados para búsqueda y descarga de podcasts/URLs.
- Conserva avisos por ventana emergente si una fuente no se puede descargar.
- Conserva OpenAI opcional y fallback local con diagnóstico del motivo de fallo.

## API key de OpenAI

Por seguridad, el script se entrega sin ninguna API key incrustada.

Edita `listening_eoi_trainer_v11.py` y pega tu clave aquí antes de compilar, solo en tu copia local:

```python
OPENAI_API_KEY = ""
```

También puedes usar una variable de entorno:

```bash
export OPENAI_API_KEY="sk-..."
```

Si la clave falla, no hay saldo, no hay conexión o la API devuelve error, el programa usará la generación local y mostrará el diagnóstico en consola.

## Windows

Ejecuta:

```bat
build_windows.bat
```

Resultado esperado:

```text
dist\ListeningEOITrainer\ListeningEOITrainer.exe
```

## macOS

Recomendado Python 3.11 o 3.12.

Ejecuta:

```bash
chmod +x build_macos.command
./build_macos.command
```

Resultado esperado:

```text
dist/Listening EOI Trainer.app
```

Si falta `lipo` o `xcode-select`, instala Command Line Tools:

```bash
xcode-select --install
```

En macOS Big Sur 11.7 puede que necesites Command Line Tools antiguas compatibles con tu sistema.

## Logs

Los scripts guardan:

```text
build_windows.log
build_macos.log
```

Si algo falla, revisa las últimas líneas del log.
