"""Secrets kept on disk encrypted (the Moodle token, the timetable and Moodle calendar links).

The key lives in instance/secret.key, created on first run and never committed.
"""
import os
import secrets

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


def _key_path(instance_path):
    return os.path.join(instance_path, 'secret.key')


def ensure_key(instance_path):
    path = _key_path(instance_path)
    if not os.path.exists(path):
        with open(path, 'wb') as f:
            f.write(Fernet.generate_key())
    with open(path, 'rb') as f:
        return f.read()


def flask_secret(instance_path):
    """The Flask session key, also kept in instance/ so a restart keeps the session."""
    path = os.path.join(instance_path, 'flask.key')
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(secrets.token_hex(32))
    with open(path, encoding='utf-8') as f:
        return f.read().strip()


def _fernet():
    return Fernet(ensure_key(current_app.instance_path))


def encrypt(text):
    return _fernet().encrypt(text.encode('utf-8')).decode('ascii')


def decrypt(box):
    if not box:
        return ''
    try:
        return _fernet().decrypt(box.encode('ascii')).decode('utf-8')
    except InvalidToken:
        return ''
