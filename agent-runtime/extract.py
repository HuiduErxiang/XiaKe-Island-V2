"""One bounded subprocess per preview. No files are persisted."""
import io, json, re, resource, sys, zipfile
from pathlib import Path

resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))
resource.setrlimit(resource.RLIMIT_CPU, (8, 9))
sys.path.insert(0, str(Path(__file__).resolve().with_name('parser-libs')))


def extract(data, ext):
    if ext in ('txt', 'md', 'csv'):
        return data.decode('utf-8-sig')
    if ext == 'pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 150:
            raise ValueError()
        return '\n'.join(f'第{i}页\n{text}' for i, page in enumerate(reader.pages, 1)
                         if (text := page.extract_text().strip()))
    from defusedxml.ElementTree import fromstring
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if len(z.infolist()) > 2500 or sum(i.file_size for i in z.infolist()) > 48 << 20:
            raise ValueError()
        def xml(name):
            return fromstring(z.read(name))
        def runs(node):
            return ''.join(t.text or '' for t in node.findall('.//{*}t'))
        def parts(pattern):
            return sorted(filter(re.compile(pattern).fullmatch, z.namelist()),
                          key=lambda name: int(re.search(r'\d+', name)[0]))
        lines = []
        if ext == 'docx':
            lines = [runs(p) for p in xml('word/document.xml').findall('.//{*}p')]
        elif ext == 'pptx':
            for name in parts(r'ppt/slides/slide\d+\.xml'):
                lines.extend(runs(p) for p in xml(name).findall('.//{*}p'))
        elif ext == 'xlsx':
            strings = [runs(si) for si in xml('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in z.namelist() else []
            for name in parts(r'xl/worksheets/sheet\d+\.xml'):
                for row in xml(name).findall('.//{*}row'):
                    cells = []
                    for cell in row.findall('{*}c'):
                        value = cell.findtext('{*}v') or runs(cell)
                        cells.append(strings[int(value)] if cell.get('t') == 's' else value)
                    lines.append('\t'.join(cells))
        return '\n'.join(lines)


try:
    text = extract(sys.stdin.buffer.read(), sys.argv[1]).strip()
    if not text or '\x00' in text or len(text.encode()) > 110000:
        raise ValueError()
    print(json.dumps({'text': text}, ensure_ascii=False))
except Exception:
    sys.exit(1)
