"""P10: round trips of add_member / remove_member / grant at the PR head the checkout runs (compare 137 vs 138)."""
import asyncio, os, sys, subprocess, json, time
from vfs.storage.backends.database import DatabaseStorage
from vfs.authority import Authority
SYSTEM = Authority.system()
PROXY = "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py"
DB = sys.argv[1]
def stats(reset=False):
    return json.loads(subprocess.run(["python3", PROXY, "--query", "15707"] + (["--reset"] if reset else []), capture_output=True, text=True, timeout=10).stdout)
async def main():
    px = subprocess.Popen(["timeout", "300", "python3", PROXY, "--listen", "15607", "--upstream", "15416", "--delay-ms", "0", "--stats-port", "15707"])
    await asyncio.sleep(1)
    st = DatabaseStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15607/{DB}")
    for i in range(3):
        await st.add_member(group=f"group:n{i}", member=f"group:n{i+1}", authority=SYSTEM)
    for i in range(50):
        await st.add_member(group="group:n3", member=f"x{i}", authority=SYSTEM)
    stats(reset=True)
    r = await st.add_member(group="group:n3", member="probe_user", authority=SYSTEM); a = stats(reset=True)
    r2 = await st.remove_member(group="group:n3", member="probe_user", authority=SYSTEM); b = stats(reset=True)
    r3 = await st.remove_member(group="group:n2", member="group:n3", authority=SYSTEM); c = stats(reset=True)
    r4 = await st.add_member(group="group:n2", member="group:n3", authority=SYSTEM); d = stats(reset=True)
    print(f"{DB}: add_member user rt={a['round_trips']} | remove_member user rt={b['round_trips']} | remove group(50) rt={c['round_trips']} | add group(50) rt={d['round_trips']}", r.success, r2.success, r3.success, r4.success)
    await st.close(); px.terminate()
asyncio.run(main())
