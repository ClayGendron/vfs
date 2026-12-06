import json, shlex, subprocess, sys
work = sys.argv[1]
print("== E1 argv vs shell=True")
r = subprocess.run(["echo", "$HOME; echo INJECTED"], capture_output=True, text=True, cwd=work, timeout=10)
print("argv  :", repr(r.stdout))
r = subprocess.run("echo $HOME; echo INJECTED", shell=True, capture_output=True, text=True, cwd=work, timeout=10)
print("shell :", repr(r.stdout.replace(__import__("os").environ["HOME"], "<HOME>")))
print("== E2 a structured value pasted into a shell line")
text = "hi; echo INJECTED"
line = f"echo --text {text}"
r = subprocess.run(line, shell=True, capture_output=True, text=True, cwd=work, timeout=10)
print("unquoted:", repr(r.stdout))
line = f"echo --text {shlex.quote(text)}"
r = subprocess.run(line, shell=True, capture_output=True, text=True, cwd=work, timeout=10)
print("quoted  :", repr(r.stdout), "line=", line)
print("== E3 first-word policy over a shell string")
for s in ["echo hi && curl http://example.invalid", "cat a.txt | sh", "ls; rm -rf ."]:
    toks = shlex.split(s)
    print(repr(s), "-> tokens", toks, "-> program", repr(toks[0]))
print("== E4 JSON-guess coercion of flag strings")
for raw in ["123", "007", "true", "null", "1e3", "[1,2]", "hello"]:
    try: v = json.loads(raw)
    except Exception: v = raw
    print(repr(raw), "->", repr(v), type(v).__name__)
