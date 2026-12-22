import socketserver,socket,threading,json,os
from cang import queue, SOCKET

class Broker(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        try:
            response={'value':queue(json.loads(self.rfile.readline(1048576)))}
        except Exception:
            response={'error':'queue operation failed'}
        self.wfile.write(json.dumps(response,ensure_ascii=False).encode()+b'\n')

def start():
    if os.path.exists(SOCKET):os.unlink(SOCKET)
    server=socketserver.ThreadingUnixStreamServer(SOCKET,Broker)
    os.chmod(SOCKET,0o660)
    threading.Thread(target=server.serve_forever,daemon=True).start()

def call(role,action,**kw):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(40)
        s.connect(SOCKET)
        s.sendall(json.dumps(dict(role=role,action=action,**kw),ensure_ascii=False).encode()+b'\n')
        return json.loads(s.makefile('rb').readline())['value']
