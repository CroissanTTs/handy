"""Exercise Android delivery and clipboard lifecycle code with inert UI and in-memory receipts."""
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT / "android/app/src/main/java/com/limelight/control"


def test_output_receipts(tmp_path):
    java_home = Path("C:/Program Files/Java/jdk-21/bin")
    tools = [str(java_home / (name + ".exe")) if (java_home / (name + ".exe")).is_file()
             else shutil.which(name) for name in ("javac", "java")]
    if not all(tools):
        pytest.skip("requires a local JDK")
    # Only the lifecycle methods run here. No Android, file transfer or clipboard service.
    panel = (CONTROL / "ControlPanel.java").read_text(encoding="utf-8")
    share = (CONTROL / "ClipboardSharing.java").read_text(encoding="utf-8")
    harness = (ROOT / "tests/java/OutputReceiptsTest.java.in").read_text(encoding="utf-8")

    def section(source, begin, end):
        i = source.index(begin)
        return source[i:source.index(end, i)]

    sections = {
        "RETAIN": section(panel, "static final class ResumeState", "private void dismissEditor"),
        "DISMISS": section(panel, "own.setOnDismissListener", "own.getWindow().setSoftInputMode"),
        "RELEASE": section(panel, "private void releaseOperation()", "private boolean textOnly()"),
        "DELIVER": section(panel, "private void deliver(", "private JSONArray parseActions"),
        "PASTE": section(panel, "private void pastePhone()", "private void textDialog()"),
        "SYNC": section(share, "private boolean active(long ticket)", "private void hint("),
        "STOP": section(share, "private void stop()", "void close()"),
    }
    for name, body in sections.items():
        harness = harness.replace("/*" + name + "*/", body)
    fixture = tmp_path / "OutputReceiptsTest.java"
    fixture.write_text(harness, encoding="utf-8")
    subprocess.run([tools[0], "-encoding", "UTF-8", "-d", tmp_path, fixture], check=True, timeout=30)
    subprocess.run([tools[1], "-cp", tmp_path, "OutputReceiptsTest"], check=True, timeout=15)
