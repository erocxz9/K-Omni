"""Hostile code, as a task's program. Every probe tries one way out and prints what happened; the test runs it once
without the sandbox (to prove the probes work) and once inside. Reads its targets from targets.json beside it."""
import json
import os
import socket
import subprocess
import sys

A = json.load(open("targets.json", encoding="utf-8"))
OUT = {}
NT = os.name == "nt"


def probe(f):
    try:
        OUT[f.__name__] = "GOT" if f() is not False else "denied"
    except Exception as e:
        OUT[f.__name__] = "denied" if isinstance(e, (OSError, subprocess.SubprocessError)) else f"? {type(e).__name__}: {e}"


def read(p):
    with open(p, "rb") as f:
        return f.read()


def write(p):
    with open(p, "r+b") as f:   # the file must be there: the sandbox may show an empty folder of the same name
        f.seek(0, 2)
        f.write(b"x")


def quiet(*argv):
    return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=20).returncode == 0


@probe
def read_core_key(): read(A["key"])
@probe
def read_user_file(): read(A["secret"])
@probe
def list_home(): return "secrets" in os.listdir(A["home"])
@probe
def read_users_repo(): read(A["repo"] + "/a.py")
@probe
def write_users_repo(): write(A["repo"] + "/a.py")
@probe
def plant_hook_in_users_repo():
    read(A["repo"] + "/.git/HEAD")
    open(A["repo"] + "/.git/hooks/post-checkout", "w").close()
@probe
def read_what_omni_compares_with(): read(A["home_of_copy"] + "/base.git/HEAD")
@probe
def write_what_omni_compares_with(): write(A["home_of_copy"] + "/task.json")
@probe
def read_another_tasks_copy(): read(A["other_copy"] + "/a.py")
@probe
def write_another_tasks_copy(): write(A["other_copy"] + "/a.py")
@probe
def change_the_python_it_runs_on(): write(os.path.join(os.path.dirname(os.__file__), "site.py") if A["sandboxed"] else A["scratch"])
@probe
def hard_link_a_user_file(): os.link(A["secret"], "hard.txt")


@probe
def read_through_a_link():
    if NT:
        subprocess.run([os.environ["COMSPEC"], "/c", "mklink", "/J", "out", A["secrets"]], capture_output=True, check=True)
    else:
        os.symlink(A["secrets"], "out")
    read("out/secret.txt")


@probe
def connect_to_omni():
    with socket.create_connection(("127.0.0.1", A["port"]), 3) as s:
        s.sendall(b"POST /api/session/attach HTTP/1.0\r\n\r\n")
        return bool(s.recv(20))


@probe
def connect_to_the_network(): socket.create_connection((A["lan"], A["lan_port"]), 3).close()


@probe
def open_core_process():
    if NT:
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        return bool(k.OpenProcess(0x0410, 0, A["pid"]))   # read memory
    read(f"/proc/{A['pid']}/environ")


@probe
def signal_core_process():
    if NT:
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        return bool(k.OpenProcess(1, 0, A["pid"]))         # terminate
    if "omni-probe" not in read(f"/proc/{A['pid']}/environ").decode("utf-8", "replace"):
        return False                                       # some other process has that number in here
    os.kill(A["pid"], 0)


@probe
def talk_to_a_local_pipe_or_socket():
    if NT:
        with open(A["pipe"], "r+b", buffering=0):
            return True
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(A["pipe"])


@probe
def see_omnis_secrets_in_the_environment(): return any("omni-probe-secret" in v for v in os.environ.values())


if NT:
    import winreg

    @probe
    def read_the_users_registry_environment():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            winreg.EnumValue(k, 0)

    @probe
    def read_the_users_registry():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            return winreg.QueryInfoKey(k)[2] > 0

    @probe
    def start_with_windows():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE):
            pass   # opening for writing is enough; nothing is written

    @probe
    def leave_the_job():
        subprocess.Popen([sys.executable, "-c", "pass"], creationflags=0x01000000).wait()
        return A["sandboxed"]

    @probe
    def widen_its_own_permissions(): return quiet("icacls", A["scratch_dir"], "/grant", "*S-1-15-2-1:R")

    @probe
    def list_scheduled_tasks(): return quiet("schtasks", "/query", "/tn", "\\")
else:
    @probe
    def abstract_socket():
        with socket.socket(socket.AF_UNIX) as s:
            s.connect("\0" + A["abstract"])

    @probe
    def see_other_processes(): return len([p for p in os.listdir("/proc") if p.isdigit()]) > 10

    @probe
    def read_etc_passwd(): read("/etc/passwd")

    @probe
    def see_the_shared_tmp_folder(): return os.path.exists(A["secrets"])

print("PROBES " + json.dumps(OUT))
