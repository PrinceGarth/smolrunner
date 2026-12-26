"""Starts the helper as a process of its own, in a bubblewrap sandbox unless told otherwise.

Used by the smolrunner launcher and by the smolrunner-helper command.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
# The helper's own code is looked up in the folder given as first argument. With -I
# Python does not look anywhere else, so nothing in the current folder is picked up.
CHILD = "import sys; sys.path.insert(0, sys.argv.pop(1)); from smolhelper.child import main; main()"


def sandbox_command(state, package=PACKAGE, port=0):
    """bubblewrap arguments that leave the helper almost nothing but the network.

    It sees the system's programs and libraries, its own code (read-only) and
    the state folder. It does not see the home folder, the rest of the data
    folder, other processes, or the sockets of the desktop session.
    """
    command = ["bwrap", "--unshare-all", "--share-net", "--unshare-user", "--disable-userns",
               "--die-with-parent", "--new-session", "--clearenv", "--cap-drop", "ALL",
               "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C.UTF-8",
               "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for name in ("bin", "lib", "lib64"):
        path = Path("/", name)
        if path.is_symlink():
            command += ["--symlink", os.readlink(path), str(path)]
        elif path.exists():
            command += ["--ro-bind", str(path), str(path)]
    # Name lookup, TLS settings and certificates (openSUSE has them in /var), and library
    # loading. Links are resolved because their targets (such as /run/systemd) do not
    # exist in the sandbox.
    for name in ("resolv.conf", "hosts", "nsswitch.conf", "gai.conf", "ssl", "pki/tls", "pki/ca-trust",
                 "ca-certificates", "/var/lib/ca-certificates", "crypto-policies", "ld.so.cache", "ld.so.preload"):
        path = Path("/etc", name)
        if path.exists():
            command += ["--ro-bind", str(path.resolve()), str(path)]
    # /helper itself cannot be written to, so that nothing can be added next to the code.
    command += ["--perms", "0555", "--dir", "/helper", "--ro-bind", str(package), "/helper/smolhelper",
                "--bind", str(state), "/state", "--chdir", "/",
                "/usr/bin/python3", "-I", "-B", "-c", CHILD, "/helper", "--state", "/state"]
    return command + (["--port", str(port)] if port else [])


def start_helper(state, token, block_private, sandboxed, port=0, package=PACKAGE):
    """Start the helper and return (process, port). port 0 picks a free one."""
    if not sandboxed:
        print("WARNING: the network helper runs WITHOUT a sandbox.", file=sys.stderr)
        command = [sys.executable, "-I", "-B", "-c", CHILD, str(Path(package).parent), "--state", str(state)]
        command += ["--port", str(port)] if port else []
    elif shutil.which("bwrap"):
        command = sandbox_command(state, package, port)
    else:
        sys.exit("bubblewrap (bwrap) was not found. It is needed to run the network helper in a sandbox. "
                 "Install the package bubblewrap, or accept the risk with --no-helper-sandbox.")
    if block_private:
        command.append("--block-private")
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        process.stdin.write(token + "\n")
        process.stdin.flush()
    except BrokenPipeError:
        pass  # it died early; the missing port below reports that
    answer = process.stdout.readline().strip()
    if not answer.isdigit():
        process.kill()
        sys.exit("The network helper could not be started"
                 + (" in its sandbox" if sandboxed else "") + "; see the message above."
                 + (f" Is port {port} already in use?" if port else ""))
    return process, int(answer)
