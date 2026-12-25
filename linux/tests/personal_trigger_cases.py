"""Exercise the real tray editor against the private profile of each client."""
import os
from pathlib import Path
import subprocess


def edit_trigger(build, old="", key="", expansion="", restore=False):
    directory = Path(os.environ["XDG_CONFIG_HOME"]) / "keyjaya"
    subprocess.run([build / "tray/keyjaya-test-edit-trigger", directory, old, key, expansion,
                    *(["restore"] if restore else [])],
                   env={**os.environ, "QT_QPA_PLATFORM":"offscreen"}, check=True, timeout=6)


def personal_trigger_cases(build, check):
    """check(key, Unicode, Legacy, plain) also exercises undo for conversions."""
    edit_trigger(build, key="QJ7", expansion="Śrī Guru!")
    check("QJ7", "Śrī Guru!", "Çré Guru!", "Sri Guru!")
    edit_trigger(build, old="QJ7", key="QJ7", expansion="Rāma & Kṛṣṇa")
    check("QJ7", "Rāma & Kṛṣṇa", "Räma & Kåñëa", "Rama & Krsna")
    edit_trigger(build, old="QJ7", key="MD", expansion="Śrī Guru!")
    check("QJ7", None, None, None)
    check("MD", "Śrī Guru!", "Çré Guru!", "Sri Guru!")
    edit_trigger(build, old="MD")
    check("MD", None, None, None)
    edit_trigger(build, old="MD", restore=True)
    check("MD", "Matsya Dāsa", "Matsya Däsa", "Matsya Dasa")
