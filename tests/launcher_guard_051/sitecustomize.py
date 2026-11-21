"""Test child network fence; never used by installed application."""
import json,os,socket
def event(kind,**kw):
    with open(os.environ['TEST051_EVENTS'],'a',encoding='utf-8') as f:f.write(json.dumps(dict(kind=kind,pid=os.getpid(),**kw))+'\n')
event('guard_loaded')
original_connect=socket.socket.connect;original_dns=socket.getaddrinfo
def connect(sock,address):
    if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1'):return original_connect(sock,address)
    event('blocked_network',address=str(address));raise RuntimeError('test forbids external network')
def dns(host,*args,**kw):
    if host in ('127.0.0.1','localhost','::1',None):return original_dns(host,*args,**kw)
    event('blocked_dns',host=str(host));raise RuntimeError('test forbids external DNS')
socket.socket.connect=connect;socket.getaddrinfo=dns
