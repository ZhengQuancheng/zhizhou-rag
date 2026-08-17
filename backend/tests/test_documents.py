from io import BytesIO

from docx import Document

from app.documents import _safe_filename, extract_text


def test_safe_filename_removes_path_and_unsafe_characters():
    assert _safe_filename("../../财务<报告>.md") == "财务_报告_.md"


def test_extract_utf8_markdown():
    assert extract_text("guide.md", "# 使用说明\n\n你好".encode()) == "# 使用说明\n\n你好"


def test_extract_docx():
    buffer = BytesIO()
    document = Document()
    document.add_paragraph("第一段")
    document.add_paragraph("第二段")
    document.save(buffer)
    assert extract_text("notes.docx", buffer.getvalue()) == "第一段\n第二段"
