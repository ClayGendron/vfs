"""A link of a set speed and length before the server: link.py LISTEN TO GBIT MS. All connections share it, as they share the link of a host. MS is added to each answer, as the way there and back."""
import socket, sys, threading, time
listen, to, rate, wait = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]) * 1e9 / 8, float(sys.argv[4]) / 1e3; lock = threading.Lock(); free = 0.0
def carry(a: socket.socket, b: socket.socket, slow: bool) -> None:
    global free
    last = 0.0
    try:
        while x := a.recv(1 << 17):
            now = time.perf_counter()
            if slow:
                with lock: free = max(free, now) + len(x) / rate; due = free
                if now - last > wait: due += wait  # an answer after a pause has made the trip anew
                if due - now > 0.0002: time.sleep(due - now)
                last = time.perf_counter()
            b.sendall(x)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
s = socket.create_server(("127.0.0.1", listen))
while True:
    a, _ = s.accept(); b = socket.create_connection(("127.0.0.1", to)); [x.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1) for x in (a, b)]
    threading.Thread(target=carry, args=(a, b, False), daemon=True).start(); threading.Thread(target=carry, args=(b, a, True), daemon=True).start()
