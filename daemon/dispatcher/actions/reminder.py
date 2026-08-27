import subprocess
import uuid


def run(text: str, minutes, seconds=None) -> dict:
    """
    seconds: optional exact-precision override. Model's schema only knows
    integer minutes, so exact sub-minute requests (e.g. "45 sec") get
    detected upstream in main.py before the model ever sees them, and
    passed here to bypass the minutes floor entirely.
    """
    if seconds is not None:
        try:
            seconds = int(seconds)
        except (TypeError, ValueError):
            return {"summary": "Bad reminder time", "detail": f"got seconds={seconds!r}"}
        if seconds <= 0:
            return {"summary": "Reminder time must be positive", "detail": ""}
        on_active = f"{seconds}s"
        display = f"{seconds}s"
    else:
        # model sometimes returns minutes as string despite schema saying integer
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            return {"summary": "Bad reminder time", "detail": f"got minutes={minutes!r}"}
        if minutes <= 0:
            return {"summary": "Reminder time must be positive", "detail": ""}
        on_active = f"{minutes}m"
        display = f"{minutes}m"

    unit_name = f"ai-butler-reminder-{uuid.uuid4().hex[:8]}"

    # systemd-run --user survives daemon restarts/reloads, unlike threading.Timer
    cmd = [
        "systemd-run",
        "--user",
        f"--unit={unit_name}",
        f"--on-active={on_active}",
        "--",
        "notify-send",
        "-a", "AI Butler",
        "Reminder",
        text,
    ]

    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=5)
    except FileNotFoundError:
        return {"summary": "systemd-run not found", "detail": "reminder not scheduled"}
    except subprocess.CalledProcessError as e:
        return {"summary": "Failed to schedule reminder", "detail": e.stderr.decode(errors="replace")}
    except subprocess.TimeoutExpired:
        return {"summary": "Timed out scheduling reminder", "detail": ""}

    return {"summary": f"Reminder set for {display}", "detail": text}
