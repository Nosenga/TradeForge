"""
Prompt 9: the Windows task that starts alpha/tick.py every 30 minutes.

    python -m alpha.schedule            show whether it's on, and when it runs next
    python -m alpha.schedule on         switch it on. From then on the bot trades the demo by itself
    python -m alpha.schedule off        switch it off
    python -m alpha.schedule preview    print the task without making it

It runs as you, only while you're logged in, because MT5 needs your desktop. It changes no power settings.
"""

import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from alpha import settings as cfg

NAME = "TradeForge ALPHA bot"
SOURCE = Path(__file__).resolve().parents[1]


def python() -> str:
    """This Python without a window, so that nothing pops up every 30 minutes."""
    quiet = Path(sys.executable).with_name("pythonw.exe")
    return str(quiet if quiet.exists() else sys.executable)


def task() -> str:
    """At 5 and 35 minutes past every hour. HFM's day opens on the hour in every time zone that counts in whole hours."""
    user = "\\".join(x for x in (os.getenv("USERDOMAIN"), os.getenv("USERNAME") or getpass.getuser()) if x)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Starts the ALPHA bot's tick.py, which trades the HFM demo account.</Description></RegistrationInfo>
  <Triggers><TimeTrigger><Repetition><Interval>PT30M</Interval></Repetition><StartBoundary>2026-01-01T00:05:00</StartBoundary></TimeTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>{escape(user)}</UserId><LogonType>InteractiveToken</LogonType></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT25M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{escape(python())}</Command>
    <Arguments>-m alpha.tick --log</Arguments>
    <WorkingDirectory>{escape(str(SOURCE))}</WorkingDirectory>
  </Exec></Actions>
</Task>
"""


def schtasks(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("do", nargs="?", choices=["on", "off", "preview"])
    do = ap.parse_args().do
    if do == "preview":
        print(task())
        return
    if sys.platform != "win32":
        raise SystemExit("This needs Windows Task Scheduler")
    if do == "on":
        file = cfg.HOME / "logs" / "task.xml"
        file.write_text(task(), encoding="utf-16")
        r = schtasks("/Create", "/TN", NAME, "/XML", str(file), "/F")
        file.unlink()
        if r.returncode:
            raise SystemExit(f"Windows didn't make the task: {(r.stderr or r.stdout).strip()}")
    elif do == "off" and not schtasks("/Query", "/TN", NAME).returncode:
        r = schtasks("/Delete", "/TN", NAME, "/F")
        if r.returncode:
            raise SystemExit(f"Windows didn't remove the task: {(r.stderr or r.stdout).strip()}")
    r = schtasks("/Query", "/TN", NAME, "/FO", "LIST")
    print(r.stdout.strip() + "\nThe schedule is ON." if not r.returncode else "The schedule is OFF. The bot only runs when you start it.")


if __name__ == "__main__":
    main()
