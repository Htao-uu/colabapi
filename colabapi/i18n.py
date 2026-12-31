"""Presentation-only locale support. English source keys never alter commands."""
from __future__ import annotations

import json
import os
from importlib.resources import files
from pathlib import Path
from .platform import config_dir

DEFAULT = 'zh-CN'
_catalogs: dict[str, tuple[str, dict[str, str]]] = {}
_current: str | None = None

def _read_catalogs() -> dict[str, tuple[str, dict[str, str]]]:
    result = {'en': ('English', {})}
    roots = (files('colabapi').joinpath('locales'), config_dir() / 'locales')
    for root in roots:
        try:
            entries = list(root.iterdir())
        except (OSError, FileNotFoundError):
            continue
        for p in entries:
            if not p.name.endswith('.json'):
                continue
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
                messages = data['messages']
                if not isinstance(data['name'], str) or not isinstance(messages, dict):
                    continue
                if not all(isinstance(k, str) and isinstance(v, str) for k,v in messages.items()):
                    continue
                result[p.name[:-5]] = (data['name'], messages)
            except (ValueError, KeyError, TypeError, OSError):
                continue
    return result

def languages() -> dict[str, str]:
    global _catalogs
    if not _catalogs:
        _catalogs = _read_catalogs()
    return {code: name for code, (name, _) in _catalogs.items()}

def current_language() -> str:
    global _current
    if _current is None:
        available = languages()
        try:
            saved = (config_dir() / 'language.txt').read_text(encoding='utf-8').strip()
        except OSError:
            saved = DEFAULT
        candidate = os.environ.get('COLABAPI_LANGUAGE', saved)
        _current = candidate if candidate in available else DEFAULT if DEFAULT in available else 'en'
    return _current

def set_language(code: str, *, persist: bool = True) -> None:
    """Set UI language; CLI children read the saved preference on startup."""
    global _current
    if code not in languages():
        raise ValueError(f'Unknown locale: {code}')
    if persist:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        temp = folder / 'language.txt.tmp'
        temp.write_text(code + '\n', encoding='utf-8')
        temp.replace(folder / 'language.txt')
        # Explicit menu selection takes priority over any inherited override.
        if 'COLABAPI_LANGUAGE' in os.environ:
            os.environ['COLABAPI_LANGUAGE'] = code
    _current = code

def tr(key: str, *args: object) -> str:
    """Look up English source text. Missing/invalid translations fall back to English."""
    code = current_language()
    value = _catalogs.get(code, ('English', {}))[1].get(key, key)
    if not args:
        return value
    try:
        return value.format(*args)
    except (IndexError, KeyError, ValueError):
        return key.format(*args)

def translate_note(message: str) -> str:
    """Translate known local connection status notes; never translate remote output."""
    import re
    if message == 'detaching (Ctrl+]) — the runtime keeps running.':
        return tr(message)
    patterns = [
        (r'(.*)\. The runtime is gone; nothing to reconnect to\.', '{0}. The runtime is gone; nothing to reconnect to.'),
        (r'the runtime rejected us \((.*)\)\. The session has ended on Colab\'s side — start a new one with `colabapi run`\.', "the runtime rejected us ({0}). The session has ended on Colab's side — start a new one with `colabapi run`."),
        (r'could not reconnect for (\d+) minutes\. Giving up\. Check `colabapi status` — the runtime may still be alive\.', 'could not reconnect for {0} minutes. Giving up. Check `colabapi status` — the runtime may still be alive.'),
        (r'connection lost(.*?) — reconnecting in (\d+)s\. Your shell is still running\.', 'connection lost{0} — reconnecting in {1}s. Your shell is still running.'),
    ]
    for pattern, key in patterns:
        m = re.fullmatch(pattern, message)
        if m:
            return tr(key, *m.groups())
    return message
