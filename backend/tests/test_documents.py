from io import BytesIO

import pytest
from docx import Document

from app.documents import _safe_filename, extract_text, is_blocked_address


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


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.1.2.3",
        "172.16.9.9",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata endpoint
        "100.64.0.1",  # CGNAT / Tailscale overlay
        "::1",
        "fd00::1",
        "fe80::1",
        "::ffff:127.0.0.1",  # loopback smuggled through an IPv4-mapped address
    ],
)
def test_internal_addresses_are_blocked(address):
    assert is_blocked_address(address) is True


@pytest.mark.parametrize(
    "address",
    [
        "1.1.1.1",
        "93.184.216.34",
        "2606:4700:4700::1111",
        "198.18.0.21",  # fake-IP answer from a transparent proxy, not a real intranet host
    ],
)
def test_routable_and_fake_ip_addresses_are_allowed(address):
    assert is_blocked_address(address) is False
