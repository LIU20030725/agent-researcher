"""Inspect a known live chat through the official Codex app-server proxy.

Default is read-only. --reload invokes the documented config/mcpServer/reload
only after that exact chat is confirmed loaded in the connected daemon.
No socket discovery, authentication files, server startup, or process killing.
Only the subprocess created here (the stdio proxy) is closed on completion.
"""
import argparse
import json
from pathlib import Path
import queue
import re
import subprocess
import threading
import time


class ProxyError(RuntimeError):
    pass


class Proxy:
    def __init__(self, executable, timeout):
        self.timeout, self.sequence = timeout, 0
        self.lines, self.stderr = queue.Queue(), []
        self.process = subprocess.Popen([executable, 'app-server', 'proxy'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8', errors='replace', bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess,'CREATE_NO_WINDOW') else 0)
        def stdout():
            for line in self.process.stdout:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                self.lines.put(item)
            self.lines.put(None)
        def stderr():
            for line in self.process.stderr:
                # Retain only error classes, never raw diagnostics or credentials.
                lowered=line.lower()
                for key, phrase in [('unsupported_platform','not supported'),('permission_denied','permission denied'),
                                    ('connection_refused','connection refused'),('missing_socket','no such file'),
                                    ('missing_socket','cannot find'),('error','error:')]:
                    if phrase in lowered and key not in self.stderr:
                        self.stderr.append(key)
        threading.Thread(target=stdout, daemon=True).start()
        threading.Thread(target=stderr, daemon=True).start()

    def send(self, method, params=None, request_id=None):
        payload={'method':method}
        if params is not None:
            payload['params']=params
        if request_id is not None:
            payload['id']=request_id
        try:
            self.process.stdin.write(json.dumps(payload)+'\n')
            self.process.stdin.flush()
        except (BrokenPipeError, OSError):
            raise ProxyError('proxy_closed') from None

    def call(self, method, params=None):
        self.sequence+=1
        request_id=self.sequence
        self.send(method,params,request_id)
        deadline=time.monotonic()+self.timeout
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise ProxyError('request_timeout:'+method)
            try:
                reply=self.lines.get(timeout=remaining)
            except queue.Empty:
                raise ProxyError('request_timeout:'+method) from None
            if reply is None:
                raise ProxyError('proxy_closed')
            if reply.get('id')!=request_id:
                continue
            if 'error' in reply:
                raise ProxyError('rpc_error:'+method+':'+str(reply['error'].get('code')))
            return reply.get('result')

    def close(self):
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            # This is our own proxy subprocess, never the daemon or desktop app.
            self.process.terminate()
            self.process.wait(timeout=3)


def loaded(proxy, thread_id):
    cursor=None
    count=0
    for _ in range(20):
        args={'limit':100}
        if cursor:
            args['cursor']=cursor
        result=proxy.call('thread/loaded/list',args)
        if not isinstance(result,dict) or not isinstance(result.get('data'),list):
            raise ProxyError('invalid_loaded_response')
        count+=len(result['data'])
        if thread_id in result['data']:
            return True,count
        cursor=result.get('nextCursor')
        if not cursor:
            return False,count
    raise ProxyError('loaded_pagination_limit')


def statuses(proxy, thread_id):
    result=proxy.call('mcpServerStatus/list',{'threadId':thread_id,'limit':100,'detail':'toolsAndAuthOnly'})
    return [{key:item.get(key) for key in ('name','runtimeStatus')}
            for item in result.get('data',[]) if item.get('name') in
            ('agent-researcher-plan','codex-research-local','agent-researcher-host-probe')]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex',required=True)
    parser.add_argument('--thread-id',required=True)
    parser.add_argument('--timeout',type=int,default=10,choices=range(1,31))
    parser.add_argument('--reload',action='store_true')
    args=parser.parse_args()
    if not Path(args.codex).is_file() or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',args.thread_id):
        parser.error('An existing Codex executable and exact thread UUID are required.')
    result={'mode':'reload' if args.reload else 'read_only','identity_verified':False,'reload_requested':False}
    proxy=None
    try:
        proxy=Proxy(str(Path(args.codex).resolve()),args.timeout)
        initialized=proxy.call('initialize',{'clientInfo':{'name':'agent_researcher_connection_check','version':'1.0.0'}})
        if not isinstance(initialized,dict):
            raise ProxyError('invalid_initialize_response')
        proxy.send('initialized')
        found,count=loaded(proxy,args.thread_id)
        result['loaded_count_checked']=count
        result['target_loaded']=found
        if not found:
            raise ProxyError('target_not_loaded_in_this_daemon')
        metadata=proxy.call('thread/read',{'threadId':args.thread_id,'includeTurns':False})
        if metadata.get('thread',{}).get('id')!=args.thread_id:
            raise ProxyError('thread_identity_mismatch')
        result['identity_verified']=True
        result['mcp_before']=statuses(proxy,args.thread_id)
        if args.reload:
            # Check again immediately before the only mutating request.
            if not loaded(proxy,args.thread_id)[0]:
                raise ProxyError('target_unloaded_before_reload')
            result['reload_requested']=True
            proxy.call('config/mcpServer/reload')
            result['reload_acknowledged']=True
            result['mcp_after']=statuses(proxy,args.thread_id)
    except (ProxyError,OSError) as error:
        result['error']=str(error) if isinstance(error,ProxyError) else 'proxy_process_failed'
    finally:
        if proxy:
            proxy.close()
            result['proxy_exit_code']=proxy.process.returncode
            result['diagnostic_classes']=proxy.stderr
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result.get('identity_verified') and 'error' not in result else 1


if __name__=='__main__':
    raise SystemExit(main())
