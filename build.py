"""Build NSO1 road blocks from a Geofabrik extract. No launcher sources required."""
import json,struct,zlib,sys,tempfile
from pathlib import Path
from collections import defaultdict
import osmium as osm
import shapely as sh
import numpy as np

levels={}
for i,line in enumerate([
    'track winter construction path cycleway footway bridleway pedestrian',
    'service road raceway turnaround escape emergency_bay private minor',
    'residential living_street unclassified busway',
    'tertiary tertiary_link tetriary',
    'secondary secondary_link',
    'primary primary_link trunk trunk_link motorway motorway_link']):
    for name in line.split():levels[name]=i

def varint(buf,v):
    n=(v<<1)^(v>>31)
    while n>=128:
        buf.append(128|(n&127))
        n>>=7
    buf.append(n)

def areas(country):
    with open('regions.bin','rb') as f:
        while head:=f.read(2):
            key=f.read(int.from_bytes(head,'big')).decode()
            rings=[]
            for _ in range(int.from_bytes(f.read(4),'big')):
                n=struct.unpack('>5i',f.read(20))[-1]
                raw=f.read(n*8)
                if key.startswith(country+'-'):
                    rings.append(sh.LineString(np.frombuffer(raw,'>i4').reshape(-1,2)))
            if rings:
                yield key,sh.make_valid(sh.build_area(sh.MultiLineString(rings)))

def encode(items):
    xs,ys=zip(*(p for _,points in items for p in points))
    x,y=min(xs),min(ys)
    box=x,y,max(xs),max(ys)
    buf=bytearray()
    for c,pts in items:
        buf.extend((c,len(pts)))
        for u,v in pts:
            varint(buf,u-x)
            varint(buf,v-y)
            x,y=u,v
    payload=zlib.compress(buf,6)
    return box,struct.pack('>6i',*box,len(payload),len(buf)),payload

def build(code):
    blocks=[]
    groups=defaultdict(list)
    def flush():
        blocks.extend(encode(items) for items in groups.values())
        groups.clear()
    with tempfile.TemporaryDirectory(dir='.') as tmp:
        ways= (osm.FileProcessor(code+'.osm.pbf')
               .with_locations('sparse_file_array,'+tmp+'/idx' if code=='RU' else 'sparse_mem_array')
               .with_filter(osm.filter.EntityFilter(osm.osm.WAY))
               .with_filter(osm.filter.KeyFilter('highway')))
        for i,w in enumerate(ways):
            if i and i%500000==0:flush()
            t=w.tags
            h=t['highway']
            if h not in levels:continue
            if h=='construction' and t.get('construction') in ('proposed','apartments','footway','path','steps','cycleway','pedestrian','bridleway','platform','corridor'):continue
            if h in ('path','cycleway','footway','bridleway','pedestrian') and t.get('motorcar',t.get('motor_vehicle','no')) in ('no','use_sidepath'):continue
            pts=[((n.x+25)//50,(n.y+25)//50) for n in w.nodes]
            for j in range(0,len(pts)-1,64):
                x,y=pts[j]
                groups[x//16000,y//16000].append((levels[h],pts[j:j+65]))
        del ways
    flush()
    tree=sh.STRtree(sh.box(*np.array([b[0] for b in blocks]).T))
    out=Path('release')
    out.mkdir(exist_ok=True)
    for key,poly in areas(code[:2]):
        if len(code)>2 and key!=code:continue
        ids=sorted(tree.query(poly,predicate='dwithin',distance=5000))
        assert ids,key
        data=struct.pack('>4sI',b'NSO1',len(ids))+b''.join(blocks[i][1] for i in ids)+b''.join(blocks[i][2] for i in ids)
        (out/(key+'.roads')).write_bytes(data)
        print(key,len(data),flush=True)

if __name__=='__main__':
    for code in sys.argv[1:]:build(code)

