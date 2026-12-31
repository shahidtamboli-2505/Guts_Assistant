"""
MS Word automation.
  1. type_in_open_word(text): pastes text into the Word window that is open
  2. create_word_doc(topic):  LLM writes the content, python-docx builds a .docx
"""
from __future__ import annotations
import datetime
import re
import time

from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

from config import OUTPUTS_DIR
from core.llm import generate_content, ERROR_PREFIXES

try:
    import pyautogui
    import pygetwindow as gw
    import pyperclip
    _HAS_PAG = True
except Exception:
    _HAS_PAG = False


def _focus_word() -> bool:
    """Bring an open MS Word window to the front."""
    if not _HAS_PAG:
        return False
    try:
        wins = [w for w in gw.getAllWindows()
                if w.title.strip().endswith(("- Word", "- Microsoft Word"))]
        if not wins:
            return False
        w = wins[0]
        if w.isMinimized:
            w.restore()
        w.activate()
        return True
    except Exception:
        return False


def type_in_open_word(text: str) -> str:
    if not _HAS_PAG:
        return "Typing into Word needs pyautogui, pygetwindow and pyperclip, sir."
    if not _focus_word():
        return "Please open a document in MS Word first, sir, then ask me again."
    time.sleep(0.5)
    old = pyperclip.paste()
    pyperclip.copy(text + " ")          # paste supports Hindi/emoji, typewrite does not
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.3)
    pyperclip.copy(old)
    return f"Typed {len(text)} characters into Word, sir."


def _add_runs(paragraph, text: str):
    """Support **bold** inside a line."""
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            run = paragraph.add_run(part)
            run.bold = i % 2 == 1
            run.font.size = Pt(12)


def create_word_doc(topic: str, length: str = "medium") -> str:
    content = generate_content(
        f"Write a well-structured document on: {topic}. "
        "Use '# Heading' lines for section headings. Clean English.",
        kind="word_doc", length=length,
    )
    if content.startswith(ERROR_PREFIXES):
        raise RuntimeError(content)
    doc = Document()
    title = doc.add_heading(topic.strip().title(), level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    for line in content.split("\n"):
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:], level=3)
        elif line.startswith("## "):
            doc.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            doc.add_heading(line[2:], level=1)
        elif line.lstrip().startswith(("- ", "* ")):
            _add_runs(doc.add_paragraph(style="List Bullet"), line.lstrip()[2:])
        elif re.match(r"^\d+[.)] ", line):
            _add_runs(doc.add_paragraph(style="List Number"), re.sub(r"^\d+[.)] ", "", line))
        else:
            _add_runs(doc.add_paragraph(), line)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = "".join(c if c.isalnum() or c in "_- " else "_" for c in topic).strip()[:50] or "document"
    out = OUTPUTS_DIR / f"{safe}_{ts}.docx"
    doc.save(out)
    return str(out)
