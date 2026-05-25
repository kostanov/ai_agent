"""Извлечение текста из поддерживаемых форматов документов."""

from __future__ import annotations

from pathlib import Path

SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}
MAX_EXTRACT_CHARS = 80_000


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        msg = (
            f"Формат {suffix} не поддерживается. "
            f"Доступны: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
        raise ValueError(msg)

    if suffix in {".txt", ".md"}:
        text = path.read_text(encoding="utf-8")
    elif suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        parts = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(parts)
    elif suffix == ".docx":
        from docx import Document

        document = Document(path)
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    else:
        msg = f"Неподдерживаемый формат: {suffix}"
        raise ValueError(msg)

    text = text.strip()
    if not text:
        return "[Файл не содержит извлекаемого текста]"

    if len(text) > MAX_EXTRACT_CHARS:
        return text[:MAX_EXTRACT_CHARS] + "\n\n...[текст обрезан для обработки моделью]"

    return text
