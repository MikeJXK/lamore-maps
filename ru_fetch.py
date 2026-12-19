import json,sys,hashlib,subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sources=json.loads(Path('russia.json').read_text())
def fetch(code):
    path=Path(code+'.osm.pbf')
    url='https://download.openstreetmap.fr/extracts/russia/'+sources[code]+'.osm.pbf'
    cmd=['curl','-fsSL','--retry-all-errors','--retry','3','--connect-timeout','20']
    digest=subprocess.check_output(cmd+[url+'.md5']).decode().split()[0]
    if not path.exists():
        subprocess.run(cmd+[url,'-o',str(path)+'.part'],check=True)
        Path(str(path)+'.part').replace(path)
    with path.open('rb') as f:assert hashlib.file_digest(f,'md5').hexdigest()==digest,code
    print(code,path.stat().st_size,flush=True)
if __name__=='__main__':
    with ThreadPoolExecutor(4) as pool:list(pool.map(fetch,sys.argv[1:] or sources))
