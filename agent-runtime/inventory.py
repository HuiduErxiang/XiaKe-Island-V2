"""Run in a fresh private directory. Argument: legacy backend directory."""
import hashlib, json, sqlite3, sys, os
from pathlib import Path
os.umask(0o077)
root = Path(sys.argv[1]).resolve()
source = sqlite3.connect((root/'database.sqlite').as_uri()+'?mode=ro', uri=True)
files = []
for ident, title, url in source.execute('SELECT id,name,url FROM cang_materials ORDER BY id'):
    path = (root/url.lstrip('/')).resolve()
    if not path.is_relative_to((root/'uploads').resolve()):
        raise ValueError('Unexpected upload path')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream,'sha256').hexdigest()
    files.append([ident,title,str(path),digest,path.stat().st_size])
with open('files.json','x') as stream:
    json.dump(files,stream)
