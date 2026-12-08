import os, tempfile
import m1_platform_block as p

with tempfile.TemporaryDirectory() as d:
    a = os.open(os.path.join(d, "lock"), os.O_RDWR | os.O_CREAT, 0o600)
    b = os.open(os.path.join(d, "lock"), os.O_RDWR | os.O_CREAT, 0o600)
    print("first lock:", p.try_lock(a), "second lock:", p.try_lock(b))
    print("junction:", p.is_junction(os.fstat(a)))
    os.close(a); os.close(b)
