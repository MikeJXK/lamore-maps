"""Publish only a complete, verified data set. Never replace an active release."""
from pathlib import Path
import hashlib,json,os,struct,sys,time,zlib
import requests

def combine(path):
    data=path.read_bytes()+path.with_suffix('.land').read_bytes()+path.with_suffix('.info').read_bytes()
    assert len(data)<=512000000
    offset=0
    for group in (['roads'],['trees','water','building','rail','border'],['place','street','light','fuel','park']):
        assert data[offset:offset+4]==(b'NSO1' if group==['roads'] else b'LAY1')
        offset+=4
        for key in group:
            if key!='roads':
                assert data[offset:offset+8].rstrip(b'\0').decode()==key
                offset+=8
            n=struct.unpack_from('>I',data,offset)[0]
            if key=='roads':assert n>0
            offset+=4
            index=data[offset:offset+24*n]
            offset+=24*n
            for x,y,X,Y,size,length in struct.iter_unpack('>6i',index):
                assert x<=X and y<=Y and len(zlib.decompress(data[offset:offset+size]))==length
                offset+=size
    assert offset==len(data)
    target=path.parent/'full'/path.name
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)
    return target

def prepare(version):
    assert len(version)==8 and version.isdigit()
    folder=Path('release')
    names=json.loads(Path('names.json').read_text(encoding='utf8'))
    assert {p.stem for p in folder.glob('*.roads')}==set(names)
    regions=[]
    for key,name in sorted(names.items(),key=lambda entry:entry[1]):
        data=combine(folder/(key+'.roads')).read_bytes()
        regions.append(dict(id=key,name=name,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
    folder=folder/'full'
    (folder/'catalog.json').write_text(json.dumps(dict(version=version,regions=regions),ensure_ascii=False),encoding='utf8')
    return sorted(folder.glob('*.roads'))+[folder/'catalog.json']

def publish(s,version,source):
    files=prepare(version)
    base='https://api.github.com/repos/MikeJXK/lamore-maps/releases'
    tag='maps-'+version
    def check(r):
        r.raise_for_status()
        return r.json()
    def get(path):return check(s.get(base+path,timeout=45))
    draft=next((r for r in get('') if r['tag_name']==tag),None)
    if not draft:
        body=('Карты с 11 слоями NSO1 + LAY1. '+source+'\n\n© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), '
              '[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). '
              '[Источники границ и лицензии](https://github.com/MikeJXK/lamore-maps/blob/main/SOURCES.md).')
        draft=check(s.post(base,json=dict(tag_name=tag,name='Карты • '+version,body=body,draft=True),timeout=45))
    assert draft['draft'], 'A release with this date already exists'
    path='/'+str(draft['id'])
    def assets():
        out={}
        for page in range(1,len(files)//100+2):
            for a in get(path+'/assets?per_page=100&page='+str(page)):out[a['name']]=a['digest']
        return out
    hashes={p.name:'sha256:'+hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    existing=assets()
    def upload(p):
        if existing.get(p.name)==hashes[p.name]:return
        for i in range(5):
            try:
                a=check(s.post(draft['upload_url'].split('{')[0],params={'name':p.name},data=p.read_bytes(),
                     headers={'Content-Type':'application/octet-stream'},timeout=120))
                assert a['digest']==hashes[p.name]
                print(p.name,flush=True)
                return
            except requests.RequestException:
                time.sleep(5*(i+1))
                if assets().get(p.name)==hashes[p.name]:return
                if i==4:raise
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:list(pool.map(upload,files))
    assert hashes==assets()
    print(check(s.patch(base+path,json={'draft':False,'make_latest':'true'},timeout=45))['html_url'])

if __name__=='__main__':
    s=requests.Session()
    s.headers['Authorization']='Bearer '+os.environ['GH_TOKEN']
    publish(s,sys.argv[1],'[Geofabrik](https://download.geofabrik.de/) и [OSM France](https://download.openstreetmap.fr/)')
