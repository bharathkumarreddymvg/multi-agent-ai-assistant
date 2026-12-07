import io
import re
from dataclasses import dataclass
from typing import Optional
from app.core.errors import ValidationFailed

ALLOWED = {
    "application/pdf": "pdf", "text/plain": "txt", "text/markdown": "md", "text/x-markdown": "md",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
EXT = {"pdf": "pdf", "txt": "txt", "md": "md", "markdown": "md", "docx": "docx"}
MAGIC = {"pdf": b"%PDF", "docx": b"PK\x03\x04"}


@dataclass
class Section:
    text: str
    page: Optional[int] = None
    heading: Optional[str] = None


def detect_kind(filename: str, content_type: str, data: bytes) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    kind = EXT.get(ext) or ALLOWED.get(content_type)
    if not kind:
        raise ValidationFailed("Unsupported file type. Allowed: PDF, TXT, DOCX, Markdown.")
    if kind in MAGIC and not data.startswith(MAGIC[kind]):
        raise ValidationFailed(f"File content does not look like a valid {kind.upper()}.")
    if kind in ("txt", "md"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationFailed("Text files must be UTF-8 encoded.")
    return kind


def extract(kind: str, data: bytes) -> list[Section]:
    if kind == "pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValidationFailed("Encrypted PDFs are not supported.")
        out = [Section(text=(p.extract_text() or ""), page=i + 1) for i, p in enumerate(reader.pages)]
    elif kind == "docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        out, heading, buf = [], None, []
        for para in d.paragraphs:
            if para.style and para.style.name.lower().startswith("heading") and para.text.strip():
                if buf:
                    out.append(Section("\n".join(buf), heading=heading))
                    buf = []
                heading = para.text.strip()
            elif para.text.strip():
                buf.append(para.text)
        if buf:
            out.append(Section("\n".join(buf), heading=heading))
    elif kind == "md":
        text = data.decode("utf-8")
        out, heading, buf = [], None, []
        for line in text.splitlines():
            m = re.match(r"^(#{1,6})\s+(.*)", line)
            if m:
                if buf:
                    out.append(Section("\n".join(buf), heading=heading))
                    buf = []
                heading = m.group(2).strip()
            else:
                buf.append(line)
        if buf:
            out.append(Section("\n".join(buf), heading=heading))
    else:
        out = [Section(text=data.decode("utf-8"))]
    out = [s for s in out if s.text.strip()]
    if not out:
        raise ValidationFailed("No extractable text found (scanned PDFs need OCR, which is not implemented).")
    return out


def chunk_sections(sections: list[Section], size: int = 800, overlap: int = 120) -> list[Section]:
    """Structure-aware: never crosses page/heading boundaries. size is in characters
    (all-minilm has a short context window, so chunks are kept small)."""
    chunks: list[Section] = []
    for sec in sections:
        text = re.sub(r"[ \t]+", " ", sec.text).strip()
        paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
        cur = ""
        for p in paras:
            while len(p) > size:  # hard-split very long paragraphs on sentence/space boundaries
                cut = max(p.rfind(". ", 0, size), p.rfind(" ", 0, size))
                cut = cut if cut > size // 2 else size
                piece, p = p[:cut + 1].strip(), p[cut + 1:].strip()
                if cur:
                    chunks.append(Section(cur, sec.page, sec.heading))
                    cur = ""
                chunks.append(Section(piece, sec.page, sec.heading))
            if len(cur) + len(p) + 1 <= size:
                cur = f"{cur}\n{p}".strip()
            else:
                if cur:
                    chunks.append(Section(cur, sec.page, sec.heading))
                tail = cur[-overlap:] if cur and overlap else ""
                cur = f"{tail} {p}".strip() if tail else p
        if cur:
            chunks.append(Section(cur, sec.page, sec.heading))
    return chunks
