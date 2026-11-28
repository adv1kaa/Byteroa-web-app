"""Read text aloud offline, using the voice that is built into Windows."""
import shutil
import subprocess

_SCRIPT = (
    "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
    "Add-Type -AssemblyName System.Speech; "
    "$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$voice.Speak([Console]::In.ReadToEnd())"
)
_process = None


class SpeechError(Exception):
    """A problem with a message that is ready to show to the user."""


def stop():
    if _process is not None and _process.poll() is None:
        _process.kill()


def speak(text):
    """Start speaking in the background (stops anything already being read)."""
    global _process
    powershell = shutil.which("powershell")
    if not powershell:
        raise SpeechError("Read aloud needs Windows PowerShell, which was not found.")
    stop()
    try:
        _process = subprocess.Popen(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        # The text goes through stdin, so it is never run as a command.
        _process.stdin.write(text.encode("utf-8"))
        _process.stdin.close()
    except OSError as error:
        raise SpeechError("Read aloud could not start on this computer.") from error
