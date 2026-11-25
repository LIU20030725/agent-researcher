"""Per-worker asynchronous dispatch gate; never freezes the service or replays work."""
import asyncio
import json
from pathlib import Path

class DispatchGate:
    def __init__(self,filename,event):
        self.path=Path(filename) if filename else None
        self.event=event;self.seq=-1;self.paused=False
        self.inflight={'model':0,'source':0};self.watcher=None
    def refresh(self):
        if self.path is None: return
        try:
            data=json.loads(self.path.read_text(encoding='utf-8'))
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
