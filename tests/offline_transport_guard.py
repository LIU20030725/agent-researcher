"""Deny unmocked socket/DNS; permit only Windows asyncio private socketpair."""
from contextlib import contextmanager
import socket,traceback
from unittest.mock import patch
@contextmanager
def deny_external_network(attempts):
    original=socket.socket.connect
    def deny(*a,**kw):attempts.append({'type':'unmocked_socket_or_dns'});raise RuntimeError('TEST external network prohibited')
    def connect(sock,address):
        if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return original(sock,address)
        return deny()
    with patch.object(socket.socket,'connect',new=connect),patch.object(socket.socket,'connect_ex',new=deny),patch.object(socket,'getaddrinfo',new=deny):
        yield
