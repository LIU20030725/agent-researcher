"""User-entered platform grants, protected by Windows at rest."""
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import re
import sys

from .native_douyin_official import SCOPE


OFFICIAL_PORTALS = {
    'github': 'https://github.com/login?return_to=%2Fsettings%2Ftokens',
    'epo_ops': 'https://developers.epo.org/',
    'douyin': 'https://developer.open-douyin.com/',
    'x': 'https://x.com/i/flow/login',
}


def available():
    return sys.platform == 'win32'


def _secret(value):
    value = value.strip()
    if not re.fullmatch(r'[!-~]{1,1024}', value):
        raise ValueError('invalid credential field')
    return value


def adapter_configuration(platform, fields):
    if platform == 'x' and fields.keys() == {'auth_token', 'ct0'}:
        cookies = {name: _secret(value) for name, value in fields.items()}
        if any(';' in value for value in cookies.values()):
            raise ValueError('invalid X session')
        return {'cookies': cookies}
    if platform == 'github' and fields.keys() == {'token'}:
        return _secret(fields['token'])
    if platform == 'epo_ops' and fields.keys() == {'consumer_key', 'consumer_secret'}:
        return {'enabled': True, 'free_only': True, 'free_account_confirmed': True,
                'consumer_key': _secret(fields['consumer_key']), 'consumer_secret': _secret(fields['consumer_secret'])}
    if platform == 'douyin' and fields.keys() == {'token', 'app_id', 'device_id', 'expires_at'}:
        device, app = fields['device_id'].strip(), fields['app_id'].strip()
        expiry = datetime.fromisoformat(fields['expires_at'].strip())
        if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
            raise ValueError('invalid expiry')
        if not re.fullmatch(r'[A-Za-z0-9_-]{3,100}', app) or not re.fullmatch(r'[1-9][0-9]{0,18}', device) or int(device) >= 2**63:
            raise ValueError('invalid application or device')
        return {'enabled': True, 'app_id': app, 'device_id': device, 'expires_at': expiry.isoformat(),
                'approved_scopes': [SCOPE], 'free_quota_confirmed': True, 'no_automatic_billing': True,
                'token': _secret(fields['token'])}
    raise ValueError('invalid credential fields')


class _Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(platform, value, *, decrypt=False):
    if not available():
        raise OSError('Windows credential protection unavailable')
    source = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    label = ('Agent Researcher/' + platform).encode('ascii')
    entropy = (ctypes.c_ubyte * len(label)).from_buffer_copy(label)
    input_blob, entropy_blob, output_blob = _Blob(len(source), source), _Blob(len(entropy), entropy), _Blob()
    operation = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    operation.argtypes = (ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob))
    operation.restype = wintypes.BOOL
    free = ctypes.windll.kernel32.LocalFree
    free.argtypes = (ctypes.c_void_p,)
    free.restype = ctypes.c_void_p
    try:
        if not operation(ctypes.byref(input_blob), None, ctypes.byref(entropy_blob), None, None, 1, ctypes.byref(output_blob)):
            raise OSError('Windows credential protection failed')
        return ctypes.string_at(output_blob.data, output_blob.size)
    finally:
        ctypes.memset(source, 0, len(source))
        if output_blob.data:
            ctypes.memset(output_blob.data, 0, output_blob.size)
            free(output_blob.data)


def protect(platform, value):
    return _dpapi(platform, value)


def unprotect(platform, value):
    return _dpapi(platform, value, decrypt=True)
