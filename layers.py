"""Regional layer supplement for the NSO1 road files."""
import math,struct,zlib,sys
from collections import defaultdict, Counter
from pathlib import Path
import osmium as osm
import shapely as sh
import numpy as np
from build import areas

blocks = defaultdict(lambda: defaultdict(list))
counts = Counter()


def add(layer, kind, rings, label=''):
    if sum(counts.values())>=65000:flush()
    x,y = rings[0][0]
    blocks[layer][x//6000,y//6000].append((kind,rings,label))
    counts[layer]+=1

def points(nodes):
    return [((n.x+25)//50,(n.y+25)//50) for n in nodes]

def markers(t,xy):
    a=t.get('amenity')
    if a=='fuel': add('fuel',0,[[xy]])

    if a=='parking': add('park',0,[[xy]])
    if t.get('highway')=='traffic_signals': add('light',0,[[xy]])
    if t.get('place') in ('city','town','village','hamlet','isolated_dwelling','suburb','neighbourhood') and t.get('name'):
        add('place',int(t.get('place') in ('city','town')),[[xy]],t.get('name:ru',t['name']))

def lines(layer,kind,pts):
    for i in range(0,len(pts)-1,128):
        add(layer,kind,[pts[i:i+129]])

class Extract(osm.SimpleHandler):
    def node(self,n):
        if len(n.tags): markers(n.tags,((n.location.x+25)//50,(n.location.y+25)//50))

    def way(self,w):
        t=w.tags
        if len(w.nodes)<2:return
        if t.get('waterway') in ('river','canal','stream','ditch','drain'):
            lines('water',1 if t['waterway']=='river' else 2,points(w.nodes))
        if t.get('railway') in ('rail','light_rail','narrow_gauge'): lines('rail',1,points(w.nodes))
        if t.get('highway') not in ('motorway','trunk','primary','secondary','tertiary','unclassified','residential','service','living_street','road','motorway_link','trunk_link','primary_link','secondary_link','tertiary_link'):return
        title=t.get('name:ru',t.get('name'))

        if not title:return
        pts=points(w.nodes)
        for i in range(0,len(pts)-1,48):
            section=pts[i:i+49]
            a,b=max(zip(section,section[1:]),key=lambda p:math.dist(*p))

            add('street',int(t['highway'] in ('motorway','trunk','primary','secondary','tertiary')),[[a,b]],title)



    def area(self,a):
        t=a.tags
        layer=None
        if 'building' in t and t['building']!='no':layer='building'
        elif t.get('natural')=='water' or t.get('waterway')=='riverbank' or t.get('landuse') in ('reservoir','basin'):layer='water'
        elif t.get('natural')=='wood' or t.get('landuse')=='forest' or t.get('leisure') in ('park','garden','nature_reserve'):layer='trees'
        poi=t.get('amenity') in ('fuel','parking')
        if not layer and not poi:return
        for ring in a.outer_rings():
            outer=points(ring)
            if len(outer)<4:continue
            if layer:add(layer,0,[outer]+[points(r) for r in a.inner_rings(ring)])
            if poi:
                p=sh.Polygon(outer).representative_point()
                markers(t,(round(p.x),round(p.y)))

def number(buf,n):
    while n>=128:
        buf.append((n&127)|128)
        n>>=7
    buf.append(n)

def encode(layer):

    for items in blocks[layer].values():
        coords=[p for _,rings,_ in items for ring in rings for p in ring]
        x=min(p[0] for p in coords)
        y=min(p[1] for p in coords)
        bounds=(x,y,max(p[0] for p in coords),max(p[1] for p in coords))
        raw=bytearray()
        for kind,rings,text in items:
            raw.append(kind)
            if layer in ('street','place'):
                word=text.encode()
                number(raw,len(word))
                raw.extend(word)
            if layer in ('building','trees','water'):number(raw,len(rings))
            for ring in rings:
                if layer in ('building','trees','water','border','rail'):number(raw,len(ring))
                for u,v in ring:
                    for d in (u-x,v-y):number(raw,(d<<1)^(d>>31))
                    x,y=u,v
        compressed=zlib.compress(raw,9)
        saved[layer].append((struct.pack('>6i',*bounds,len(compressed),len(raw)),compressed))

saved=defaultdict(list)
def flush():
    for layer in blocks:encode(layer)
    blocks.clear()
    counts.clear()

def write(key,poly,trees):
    for suffix,keys in [('land',['trees','water','building','rail','border']),('info',['place','street','light','fuel','park'])]:
        target=Path('release',key+'.'+suffix)
        with target.open('wb') as f:
            f.write(b'LAY1')
            for layer in keys:
                if layer=='border':
                    for area in sh.get_parts(poly):
                        if area.geom_type!='Polygon':continue
                        for ring in sh.get_rings(area):
                            lines('border',1,[(int(x),int(y)) for x,y in ring.coords])
                    flush()
                    parts=saved.pop('border',[])
                elif key.startswith('RU-'):parts=saved[layer]
                else:
                    parts=[saved[layer][i] for i in sorted(trees[layer].query(poly,predicate='dwithin',distance=1500))] if layer in trees else []
                f.write(struct.pack('>8sI',layer.encode(),len(parts)))
                for header,_ in parts:f.write(header)
                for _,data in parts:f.write(data)
        print(target,target.stat().st_size,flush=True)

def build_layers(code):
    saved.clear()
    Path('release').mkdir(exist_ok=True)
    handler=Extract()
    proc=osm.FileProcessor(code+'.osm.pbf').with_locations('sparse_mem_array').with_areas().with_filter(
        osm.filter.KeyFilter('amenity','place','highway','waterway','railway','natural','building','landuse','leisure'))
    for obj in proc:
        if obj.is_node():handler.node(obj)
        elif obj.is_area():handler.area(obj)
        elif obj.is_way():handler.way(obj)
    flush()
    trees={}
    if not code.startswith('RU-'):
        for layer,parts in saved.items():
            boxes=np.array([struct.unpack_from('>4i',p[0]) for p in parts])
            if len(boxes):trees[layer]=sh.STRtree(sh.box(*boxes.T))
    built=[]
    for key,poly in areas(code[:2]):
        if len(code)==2 or key==code:
            write(key,poly,trees)
            built.append(key)
    assert built,code
if __name__=='__main__':
    for code in sys.argv[1:]:build_layers(code)
