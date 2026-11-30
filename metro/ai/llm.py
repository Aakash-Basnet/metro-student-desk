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
    found = {'running': False, 'has_model': False, 'models': []}
    try:
        res = requests.get(f'{base()}/api/tags', timeout=2)
        names = [m['name'] for m in res.json().get('models', [])]
        found = {'running': True, 'models': names, 'has_model': model() in names or f'{model()}:latest' in names}
    except (requests.RequestException, ValueError):
        pass
    _seen.update(at=time.monotonic(), key=key, value=found)
    return {**out, **found}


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
