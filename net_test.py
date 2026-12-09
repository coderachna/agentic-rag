import socket, time

host = "generativelanguage.googleapis.com"
t = time.time()
infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
print(f"DNS lookup: {time.time() - t:.1f} s")

for family, _, _, _, addr in infos:
    name = "IPv6" if family == socket.AF_INET6 else "IPv4"
    s = socket.socket(family, socket.SOCK_STREAM)
    s.settimeout(10)
    t = time.time()
    try:
        s.connect(addr)
        print(f"{name} {addr[0]}: connected in {time.time() - t:.1f} s")
    except Exception as e:
        print(f"{name} {addr[0]}: FAILED after {time.time() - t:.1f} s ({e})")
    finally:
        s.close()