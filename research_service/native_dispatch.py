"""Per-worker asynchronous dispatch gate; never freezes the service or replays work."""
import asyncio
import json
import os
from pathlib import Path

def read_control(path):
    if os.name != 'nt':
        return path.read_text(encoding='utf-8')
    # A default Windows text reader denies delete sharing, which prevents the
    # controller's atomic replacement while the worker reads this tiny file.
    import ctypes
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                       ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    create.restype = ctypes.c_void_p
    handle = create(str(path), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except Exception:
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(descriptor, 'r', encoding='utf-8') as stream:
        return stream.read()

class DispatchGate:
    def __init__(self,filename,event):
        self.path=Path(filename) if filename else None
        self.event=event;self.seq=-1;self.paused=False
        self.inflight={'model':0,'source':0};self.watcher=None
    def refresh(self):
        if self.path is None: return
        try:
            data=json.loads(read_control(self.path))
            seq=data['seq'];paused=data['paused']
            if type(seq) is not int or type(paused) is not bool or seq<=self.seq: return
        except (OSError,ValueError,KeyError,TypeError): return
        self.seq=seq;self.paused=paused
        self.event('paused' if paused else 'dispatch_resumed',control_seq=seq,inflight_operations=dict(self.inflight))
    async def wait(self):
        self.refresh()
        while self.paused:
            await asyncio.sleep(.05);self.refresh()
    async def run(self,kind,call):
        await self.wait()
        self.inflight[kind]+=1
        try: return await call()
        finally:
            self.inflight[kind]-=1
            if self.paused: self.event('pause_inflight_updated',control_seq=self.seq,inflight_operations=dict(self.inflight))
    async def __aenter__(self):
        async def watch():
            while True:
                self.refresh();await asyncio.sleep(.05)
        self.watcher=asyncio.create_task(watch());return self
    async def __aexit__(self,*args):
        self.watcher.cancel();await asyncio.gather(self.watcher,return_exceptions=True)

def gate_methods(instance,gate,names,kind):
    for name in names:
        original=getattr(instance,name,None)
        if original is None: continue
        async def wrapped(*args,_original=original,**kwargs):
            return await gate.run(kind,lambda:_original(*args,**kwargs))
        setattr(instance,name,wrapped)
    return instance
