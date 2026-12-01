"""Extract source text and build page-aware chunks. No OCR or remote service."""
from dataclasses import dataclass
import re
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 200
MAX_CHARS = 250_000

@dataclass(frozen=True)
class Chunk:
    page: int | None
    text: str
    id: str


def normalize(text):
    return ' '.join(text.split())


def read_document(name, data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Файл порожній або перевищує 20 МБ.')
    ext = Path(name).suffix.lower()
    if ext == '.pdf':
        import fitz
        with fitz.open(stream=data, filetype='pdf') as doc:
            if doc.needs_pass:
                raise ValueError('PDF захищено паролем.')
            if len(doc) > MAX_PAGES:
                raise ValueError('Вибери фрагмент PDF до 200 сторінок.')
            pages = [(i+1, p.get_text(sort=True)) for i, p in enumerate(doc)]
    elif ext == '.txt':
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1251')
        pages = [(None, text)]
    else:
        raise ValueError('Підтримуються PDF та TXT.')
    return prepare_pages(pages)


def prepare_pages(pages):
    pages = [(p, normalize(t)) for p,t in pages]
    skipped = [p for p,t in pages if len(t) < 30]
    pages = [(p,t) for p,t in pages if len(t) >= 30]
    total = sum(len(t) for _,t in pages)
    if total < 100:
        raise ValueError('Замало тексту. Для сканованого PDF потрібен OCR; встав розпізнаний текст вручну.')
    if total > MAX_CHARS:
        raise ValueError('Документ завеликий (понад 250 000 символів). Вибери одну лекцію або її частину.')
    chunks = []
    for page, text in pages:
        # Split at word boundaries; overlapping context reduces cut-off sentences.
        words = text.split()
        start = 0
        while start < len(words):
            end, chars = start, 0
            while end < len(words) and chars + len(words[end]) + 1 <= 2600:
                chars += len(words[end]) + 1
                end += 1
            if end == start:  # pathological very long token
                end += 1
            piece = ' '.join(words[start:end])[:2600]
            chunks.append(Chunk(page, piece, f'chunk-{len(chunks)+1}'))
            if end == len(words):
                break
            start = max(start+1, end-25)
    return chunks, {'chars': total, 'pages_with_text': len(pages), 'skipped_pages': skipped, 'chunks': len(chunks)}
