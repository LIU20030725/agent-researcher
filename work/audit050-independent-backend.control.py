"""Actual Windows delete-sharing collisions; isolated SQLite, no worker process."""
import asyncio, ctypes, hashlib, json, sys, tempfile, threading, time, uuid
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch, NativePlan, NativeStart, NativeConflict
from research_service.native_dispatch import read_control

kernel=ctypes.WinDLL('kernel32',use_last_error=True)
kernel.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
kernel.CreateFileW.restype=ctypes.c_void_p
kernel.CloseHandle.argtypes=[ctypes.c_void_p];kernel.CloseHandle.restype=ctypes.c_int
def hold(path):
    # Mirrors a reader that permits reads/writes, but not DELETE/rename sharing.
    handle=kernel.CreateFileW(str(path),0x80000000,3,None,3,0,None)
    if handle==ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    return handle

async def run():
    rows=[]
    with tempfile.TemporaryDirectory(prefix='control050-') as directory:
        store=Store(str(Path(directory)/'isolated.sqlite')); native=NativeResearch(store)
        async def held(_): await asyncio.Future()
        native.run=held
        try:
            for name,paused,transient in [('transient_pause',False,True),('permanent_pause',False,False),('permanent_resume',True,False)]:
                plan=native.create_plan(NativePlan(query='Synthetic control',outline=['One'],sources=['web']))
                task=await native.start(plan['plan_id'],NativeStart(expected_hash=plan['plan_hash'],idempotency_key=uuid.uuid4().hex,model='synthetic',confirmed=True))
                tid=task['task_id']; await asyncio.sleep(0)
                task=native.get(tid);task.update(status='paused' if paused else 'running',pause_requested=paused,control_seq=10);native.save(task)
                control=Path(directory)/(tid+'.json');native.controls[tid]=control;native._write_control(task)
                before=native.get(tid); disk_before=control.read_text();handle=hold(control)
                release=None
                if transient:
                    def close_later(): time.sleep(.04);kernel.CloseHandle(handle)
                    release=threading.Thread(target=close_later);release.start()
                error=None;started=time.monotonic()
                try: (native.resume if paused else native.pause)(tid)
                except Exception as exc: error=exc
                elapsed=time.monotonic()-started
                if release: release.join()
                else: kernel.CloseHandle(handle)
                after=native.get(tid);disk=control.read_text()
                passed=(error is None and after['status']=='pausing' and after['control_seq']==11 and json.loads(disk)=={'seq':11,'paused':True}) if transient else (isinstance(error,NativeConflict) and after==before and disk==disk_before)
                rows.append(dict(case=name,passed=passed,error=type(error).__name__ if error else None,elapsed_seconds=elapsed,status_before=before['status'],status_after=after['status'],sequence_after=after['control_seq'],persistent_snapshot_unchanged=after==before))
                worker=native.workers.pop(tid);worker.cancel();await asyncio.gather(worker,return_exceptions=True);native.controls.pop(tid)
            # Unthrottled concurrent real reader versus 200 pause/resume publications.
            native.workers[tid]=asyncio.create_task(held(tid));native.controls[tid]=control
            stop=threading.Event();read_errors=[];reads=[]
            def read_continuously():
                while not stop.is_set():
                    try: reads.append(json.loads(read_control(control)))
                    except Exception as exc: read_errors.append(type(exc).__name__)
            reader=threading.Thread(target=read_continuously);reader.start();control_errors=[]
            try:
                for index in range(200):
                    try: (native.resume if index%2==0 else native.pause)(tid)
                    except Exception as exc: control_errors.append(type(exc).__name__)
            finally: stop.set();reader.join()
            final=native.get(tid)
            rows.append(dict(case='unthrottled_200_transitions_with_real_reader',passed=not read_errors and not control_errors and bool(reads) and final['control_seq']==210,reader_snapshots=len(reads),reader_errors=read_errors,control_errors=control_errors,final_sequence=final['control_seq']))
            worker=native.workers.pop(tid);worker.cancel();await asyncio.gather(worker,return_exceptions=True);native.controls.pop(tid)
        finally: store.db.close()
    return rows

if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('No process')): rows=asyncio.run(run())
    result=dict(results=rows,network_attempts=attempts,source_sha256={n:hashlib.sha256((ROOT/'research_service'/n).read_bytes()).hexdigest() for n in ('native_research.py','native_dispatch.py')},scope='actual Windows file sharing handles, isolated SQLite, synthetic held coroutine, no services')
    Path(__file__).with_suffix('.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2));sys.exit(int(any(not r['passed'] for r in rows)))
