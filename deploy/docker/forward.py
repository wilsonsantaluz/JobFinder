"""Encaminha 0.0.0.0:PORT -> 127.0.0.1:PORT dentro do container.
O dashboard continua escutando só em loopback; a exposição externa é decidida
pelo mapeamento de porta do compose (somente 127.0.0.1 do host)."""
import socket, sys, threading
port = int(sys.argv[1])
def pipe(a, b):
    try:
        while (d := a.recv(65536)):
            b.sendall(d)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try: s.close()
            except OSError: pass
def handle(c):
    try:
        u = socket.create_connection(("127.0.0.1", port), timeout=5)
    except OSError:
        c.close(); return
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("0.0.0.0", port + 1)); srv.listen(32)
while True:
    c, _ = srv.accept(); handle(c)
