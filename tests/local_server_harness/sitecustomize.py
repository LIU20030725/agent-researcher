"""Test subprocess: allow loopback only; record and block any external dispatch."""
import ipaddress,os,socket
from pathlib import Path
original_connect=socket.socket.connect
original_connect_ex=socket.socket.connect_ex
original_dns=socket.getaddrinfo
def allowed(host):
    if host=='localhost':return True
    try:return ipaddress.ip_address(host).is_loopback
    except ValueError:return False
def blocked():
    with Path(os.environ['TEST_EXTERNAL_ATTEMPTS']).open('a',encoding='utf-8') as out:out.write('external network attempt blocked\n')
    raise RuntimeError('TEST: external network prohibited')
def connect(sock,address):
    if not isinstance(address,tuple) or not allowed(address[0]):return blocked()
    return original_connect(sock,address)
def connect_ex(sock,address):
    if not isinstance(address,tuple) or not allowed(address[0]):return blocked()
    return original_connect_ex(sock,address)
def dns(host,*args,**kw):
    if not allowed(host):return blocked()
    return original_dns(host,*args,**kw)
socket.socket.connect=connect;socket.socket.connect_ex=connect_ex;socket.getaddrinfo=dns
