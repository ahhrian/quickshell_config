"""Regression test using real Quickshell/QML against an isolated fake compositor.

Run with python3 services/tests/test_hyprland_state.py (requires qs and hyprctl).
No windows are created and the live compositor is never contacted.
"""

import json, os, pathlib, socket, subprocess, tempfile, threading, time
project=pathlib.Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix='qs-workspace-ipc-',dir='/tmp') as tmp:
    root=pathlib.Path(tmp)
    runtime=root/'runtime'; runtime.mkdir(mode=0o700)
    sockets=runtime/'hypr/fixture'; sockets.mkdir(parents=True)
    state={'active':6,'docked':False,'workspaces':[6], 'clients':[(0xabc001,6,'org.mozilla.firefox')]}
    requests=[]; event_peers=[]
    def snapshot(kind):
        if kind=='j/status': return {'configProvider':'lua'}
        if kind=='j/monitors':
            monitors=[{'id':0,'name':'eDP-1','description':'fixture','focused':not state['docked'],'x':0,'y':0,'width':1920,'height':1080,'scale':1,'activeWorkspace':{'id':state['active'],'address':str(state['active']),'name':str(state['active'])},'specialWorkspace':{'name':''}}]
            if state['docked']:
                monitors.append(dict(monitors[0], id=1, name='HDMI-A-1', focused=True, activeWorkspace={'id':1,'address':'1','name':'1'}))
            return monitors
        if kind=='j/workspaces': return [{'id':i,'address':str(i),'name':str(i),'monitor':'HDMI-A-1' if state['docked'] and i==1 else 'eDP-1','monitorID':1 if state['docked'] and i==1 else 0,'hasfullscreen':False} for i in state['workspaces']]
        if kind=='j/clients': return [{'address':hex(addr),'class':app,'initialClass':app,'title':'Fixture','workspace':{'id':ws,'address':str(ws),'name':str(ws)},'monitor':0,'mapped':True,'hidden':False} for addr,ws,app in state['clients']]
        raise AssertionError(kind)
    def answer(conn):
        with conn:
            kind=conn.recv(4096).decode()
            requests.append(kind)
            if kind.startswith('[[BATCH]]'):
                data='\n\n'.join(json.dumps(snapshot(k.strip())) for k in kind[len('[[BATCH]]'):].split(';') if k.strip())
            else:
                data=json.dumps(snapshot(kind))
            # Reproduce the early-refresh collision with native initialization.
            time.sleep(.08 if kind=='j/status' else .20)
            conn.sendall(data.encode())
    def accept_requests(sock):
        while True:
            try: conn,_=sock.accept()
            except OSError: return
            threading.Thread(target=answer,args=(conn,),daemon=True).start()
    def accept_events(sock):
        while True:
            try: conn,_=sock.accept()
            except OSError: return
            event_peers.append(conn)
    servers=[]
    for name,worker in [('.socket.sock',accept_requests),('.socket2.sock',accept_events)]:
        sock=socket.socket(socket.AF_UNIX); sock.bind(str(sockets/name)); sock.listen(); servers.append(sock)
        threading.Thread(target=worker,args=(sock,),daemon=True).start()
    # Headless Qt has no desktop icon engine. Supply absolute test icons via
    # desktop entries so icon rendering is independent of the installed theme.
    data=root/'data'; apps=data/'applications'; apps.mkdir(parents=True)
    icon=root/'fixture.svg'
    icon.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" fill="red"/></svg>')
    for app in ('org.mozilla.firefox','org.gnome.Nautilus'):
        (apps/(app+'.desktop')).write_text('[Desktop Entry]\nType=Application\nName=Fixture '+app+'\nExec=true\nIcon='+str(icon)+'\nStartupWMClass='+app+'\n')
    qml=root/'shell.qml'
    qml.write_text('''import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import "'''+(project/'services').as_uri()+'''"
import "'''+(project/'plugins/bar/components').as_uri()+'''"
ShellRoot {
    Workspaces { id: widget; screen: QtObject { property string name: "eDP-1" } }
    Workspaces { id: externalWidget; screen: QtObject { property string name: "HDMI-A-1" } }
    Component.onCompleted: HyprlandState.scheduleRefresh()
    IpcHandler {
        target: "probe"
        function status(): string {
            return JSON.stringify({ready: HyprlandState.ready, active: widget.activeWorkspaceId, pills: widget.status(), external: externalWidget.status()});
        }
    }
}
''')
    env=dict(os.environ,HYPRLAND_INSTANCE_SIGNATURE='fixture',XDG_RUNTIME_DIR=str(runtime),QT_QPA_PLATFORM='offscreen',XDG_DATA_HOME=str(data),XDG_CACHE_HOME=str(root/'cache'),XDG_STATE_HOME=str(root/'state'),QS_ICON_THEME='kora')
    env.pop('WAYLAND_DISPLAY', None)
    env.pop('DISPLAY', None)
    proc=subprocess.Popen(['qs','-p',str(qml),'--no-color'],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    def get():
        out=subprocess.run(['qs','ipc','-p',str(qml),'call','probe','status'],env=env,capture_output=True,text=True,timeout=3)
        if out.returncode: return None
        return json.loads(out.stdout)
    def wait(check,label):
        result=None
        for _ in range(30):
            result=get()
            if result and check(result):
                print('PASS:',label,flush=True); return
            if proc.poll() is not None: break
            time.sleep(.1)
        print('Requests:', requests, flush=True)
        raise AssertionError((label,result))
    def app_in(s,ws,addr):
        return any(p['id']==ws and p['iconCount'] and any(a['address'].removeprefix('0x')==addr for a in p['apps']) for p in s['pills'])
    passed=False
    try:
        wait(lambda s:s['ready'] and s['active']==6 and app_in(s,6,'abc001'),'cold start on workspace 6 shows correct highlight and Firefox icon')
        # Send the new app event while an earlier full snapshot is outstanding.
        before=sum(r.startswith('[[BATCH]]') for r in requests)
        for peer in event_peers: peer.sendall(b'workspacev2>>6,6\n')
        for _ in range(100):
            if sum(r.startswith('[[BATCH]]') for r in requests)>before: break
            time.sleep(.01)
        else: raise AssertionError('No batch request after workspace event')
        # Deliberately omit createworkspacev2: reproduce the dropped-openwindow path.
        state['workspaces'].append(7); state['clients'].append((0xabc002,7,'org.gnome.Nautilus'))
        for peer in event_peers: peer.sendall(b'openwindow>>abc002,7,org.gnome.Nautilus,Fixture\n')
        wait(lambda s:app_in(s,7,'abc002'),'recover an app whose workspace creation event was missed')
        state['active']=7
        for peer in event_peers: peer.sendall(b'workspacev2>>7,7\n')
        wait(lambda s:s['active']==7 and next(p for p in s['pills'] if p['id']==7)['active'],'workspace switch updates highlight')
        state['clients'][0]=(0xabc001,7,'org.mozilla.firefox')
        for peer in event_peers: peer.sendall(b'movewindowv2>>abc001,7,7\n')
        wait(lambda s:app_in(s,7,'abc001') and not app_in(s,6,'abc001'),'moving a window moves its icon')
        state['docked']=True; state['workspaces'].append(1)
        for peer in event_peers: peer.sendall(b'monitoraddedv2>>1,HDMI-A-1,Fixture\nfocusedmon>>HDMI-A-1,1\n')
        wait(lambda s:any(p['id']==7 and p['active'] for p in s['pills']) and any(p['id']==1 and p['active'] for p in s['external']), 'each monitor highlights its own active workspace')
        count=len(requests); time.sleep(.8)
        assert len(requests)==count, 'refresh loop did not settle'
        print('PASS: refreshes settle without continuous polling',flush=True)
        passed=True
    finally:
        proc.terminate()
        output=proc.communicate(timeout=5)[0]
        if not passed:
            print(output[-4500:])
        assert ' ERROR' not in output, output
        for sock in servers: sock.close()
        for peer in event_peers: peer.close()
