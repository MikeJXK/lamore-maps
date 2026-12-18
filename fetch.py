import subprocess,sys,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sources=dict(AZ='asia/azerbaijan',AM='asia/armenia',BY='europe/belarus',KZ='asia/kazakhstan',KG='asia/kyrgyzstan',MD='europe/moldova',TJ='asia/tajikistan',TM='asia/turkmenistan',UZ='asia/uzbekistan',RU='russia')
def fetch(code):
    path=Path(code+'.osm.pbf')
    url='https://download.geofabrik.de/'+sources[code]+'/'+sources[code].split('/')[-1]+'-latest.osm.pbf'
    cmd=['curl','-fsSL','--retry-all-errors','--retry','4','--connect-timeout','20']
    digest=subprocess.check_output(cmd+[url+'.md5']).decode().split()[0]
    if not path.exists():subprocess.run(cmd+[url,'-o',str(path)],check=True)
    with path.open('rb') as f:assert hashlib.file_digest(f,'md5').hexdigest()==digest,code
    print(code,path.stat().st_size,flush=True)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:list(pool.map(fetch,sys.argv[1:]))
