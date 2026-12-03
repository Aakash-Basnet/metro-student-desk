"""The local model through Ollama (one model for everything: the reminders, what to study, the roadmaps and the assistant).

Nothing leaves the computer. When Ollama is not running, every AI feature says so and the plain code version is used instead.
"""
import json
import re
import time

import requests

from ..db import setting

DEFAULT_MODEL = 'qwen3:4b-instruct'


def base():
    return str(setting('ollama_url', 'http://127.0.0.1:11434')).rstrip('/')


def model():
    return setting('ollama_model', DEFAULT_MODEL)


def enabled():
    return bool(setting('ai_on', True))


class AIUnavailable(Exception):
    pass


_seen = {'at': 0.0, 'key': None, 'value': None}


def status():
    """{'on': bool, 'running': bool, 'has_model': bool, 'models': [...]} for Settings and the badges.
    Asked of Ollama at most every 10 seconds (every page shows it); not at all when the AI is switched off."""
    out = {'on': enabled(), 'running': False, 'has_model': False, 'models': [], 'model': model()}
    if not out['on']:
        return out
    key = (base(), model())
    if _seen['key'] == key and time.monotonic() - _seen['at'] < 10:
        return {**out, **_seen['value']}
    found = _ask_tags()
    if not found['running'] and _start_ollama():
        found = _ask_tags()
    _seen.update(at=time.monotonic(), key=key, value=found)
    return {**out, **found}


def _ask_tags():
    try:
        res = requests.get(f'{base()}/api/tags', timeout=2)
        names = [m['name'] for m in res.json().get('models', [])]
        return {'running': True, 'models': names, 'has_model': model() in names or f'{model()}:latest' in names}
    except (requests.RequestException, ValueError):
        return {'running': False, 'has_model': False, 'models': []}


# ------------------------------------------------------------------ Ollama started by the app, and closed with it

_started = {'tried': False, 'proc': None}


def _ollama_exe():
    import os
    import shutil
    found = shutil.which('ollama')
    if found:
        return found
    local = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Ollama', 'ollama.exe')
    return local if os.path.isfile(local) else None


def _start_ollama():
    """Starts `ollama serve` once when the AI is wanted, Ollama is installed but not running, and it would run on this
    computer. Returns True when it came up. What the app starts it closes on exit (with the model runners under it), so
    nothing is left holding memory. Never in tests; METRO_OLLAMA_AUTOSTART=0 turns it off."""
    import os
    import subprocess
    from urllib.parse import urlparse
    from flask import current_app, has_app_context
    if _started['tried'] or (has_app_context() and current_app.testing) or os.environ.get('METRO_OLLAMA_AUTOSTART') == '0':
        return False
    _started['tried'] = True
    if urlparse(base()).hostname not in ('127.0.0.1', 'localhost'):
        return False
    exe = _ollama_exe()
    if not exe:
        return False
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        _started['proc'] = subprocess.Popen([exe, 'serve'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            creationflags=flags, start_new_session=os.name != 'nt')
    except OSError:
        return False
    import atexit
    atexit.register(_stop_ollama)              # Ctrl+C or a normal exit
    if os.name == 'nt':
        _tie_to_this_process(_started['proc'])  # any other end (the window closed, the process killed)
    for _ in range(40):                        # up to ten seconds, once
        time.sleep(0.25)
        if _ask_tags()['running']:
            return True
    return False


_job = {'handle': None}


def _tie_to_this_process(proc):
    """Windows: puts the started Ollama in a job that closes with this process, so Windows ends Ollama and its runners
    however the app ends. Best effort: without it, the exit handler still closes them on Ctrl+C."""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE

        class LIMIT(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ('ReadOps', 'WriteOps', 'OtherOps', 'ReadBytes', 'WriteBytes', 'OtherBytes')]

        class EXTENDED(ctypes.Structure):
            _fields_ = [('Basic', LIMIT), ('Io', IO), ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]

        job = k32.CreateJobObjectW(None, None)
        info = EXTENDED()
        info.Basic.LimitFlags = 0x2000                  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))   # 9: extended limits
        handle = k32.OpenProcess(0x0001 | 0x0100, False, proc.pid)                       # terminate | set quota
        if handle and k32.AssignProcessToJobObject(job, handle):
            _job['handle'] = job                        # kept open for the life of this process; closing it ends Ollama
        if handle:
            k32.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - the exit handler still closes Ollama
        pass


def _stop_ollama():
    """Closes the Ollama the app started, with its runners (on Windows they outlive the server otherwise)."""
    import os
    import signal
    import subprocess
    p = _started['proc']
    if not p or p.poll() is not None:
        return
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(p.pid, signal.SIGTERM)
    except OSError:
        pass


def ready():
    s = status()
    return s['on'] and s['running'] and s['has_model']


def parse_json(text):
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r'\{.*\}', text or '', re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                pass
    raise AIUnavailable('The model did not give a usable answer.')


def ask_json(system, prompt, num_predict=1500, timeout=300, temperature=0.3, num_ctx=8192):
    if not enabled():
        raise AIUnavailable('AI is switched off in Settings.')
    last = None
    for _ in range(2):  # once more: a broken answer is rare in JSON mode
        try:
            res = requests.post(f'{base()}/api/generate', timeout=timeout, json={
                'model': model(), 'system': system, 'prompt': prompt, 'format': 'json', 'stream': False,
                'options': {'temperature': temperature, 'num_ctx': num_ctx, 'num_predict': num_predict},
            })
        except requests.RequestException as e:
            raise AIUnavailable('Ollama is not running.') from e
        if res.status_code != 200:
            raise AIUnavailable(f'Ollama answered HTTP {res.status_code}: {res.text[:200]}')
        try:
            return parse_json(res.json().get('response', ''))
        except AIUnavailable as e:
            last = e
    raise last


def chat(messages, tools=None, timeout=180):
    if not enabled():
        raise AIUnavailable('AI is switched off in Settings.')
    body = {'model': model(), 'messages': messages, 'stream': False,
            'options': {'temperature': 0.2, 'num_ctx': 8192, 'num_predict': 700}}
    if tools:
        body['tools'] = tools
    try:
        res = requests.post(f'{base()}/api/chat', json=body, timeout=timeout)
    except requests.RequestException as e:
        raise AIUnavailable('Ollama is not running.') from e
    if res.status_code != 200:
        raise AIUnavailable(f'Ollama answered HTTP {res.status_code}: {res.text[:200]}')
    return res.json().get('message', {})
