"""Entrada vetorial, consulta STAC e proposta de cobertura. Apenas GDAL + stdlib."""
import datetime as dt
import html
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = 'https://data.inpe.br/bdc/stac/v1/'
COLLECTION = 'CB4A-WPM-PCA-FUSED-1'
ID_RE = re.compile(r'CBERS4A_WPM_PCA_RGB321_\d{8}_\d+_\d+$')

def geo():
    from osgeo import gdal, ogr, osr
    gdal.UseExceptions(); ogr.UseExceptions()
    return gdal, ogr, osr

def crs(epsg):
    _, _, osr = geo()
    s = osr.SpatialReference(); s.ImportFromEPSG(epsg)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return s

def atomic_json(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def request_json(url, body=None, method=None):
    for attempt in range(4):
        try:
            data = None if body is None else json.dumps(body).encode()
            req = urllib.request.Request(url, data=data, method=method,
                  headers={'User-Agent': 'FluxoCBERS/1.0', 'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError) as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code not in (408,429,500,502,503,504):
                raise
            if attempt == 3: raise
            time.sleep(2 ** attempt)

def polygonal(g):
    _, ogr, _ = geo()
    multi = ogr.Geometry(ogr.wkbMultiPolygon)
    def add(q):
        if ogr.GT_Flatten(q.GetGeometryType()) == ogr.wkbPolygon: multi.AddGeometry(q)
        else:
            for i in range(q.GetGeometryCount()): add(q.GetGeometryRef(i))
    if g is not None and not g.IsEmpty(): add(g)
    return multi

def normalize_vector(source, destination, layer_name=None, field='MI'):
    _, ogr, osr = geo()
    ds = ogr.Open(str(source), 0)
    if ds is None: raise ValueError('Nao foi possivel abrir o vetor: ' + str(source))
    if layer_name:
        layer = ds.GetLayerByName(layer_name)
    elif ds.GetLayerCount() == 1:
        layer = ds.GetLayer(0)
    else:
        names = [ds.GetLayer(i).GetName() for i in range(ds.GetLayerCount())]
        raise ValueError('Informe --camada. Camadas disponiveis: ' + ', '.join(names))
    if layer is None: raise ValueError('Camada nao encontrada: ' + str(layer_name))
    if layer.GetLayerDefn().GetFieldIndex(field) < 0:
        raise ValueError('Campo MI nao encontrado. Campos: ' + ', '.join(f.name for f in layer.schema))
    source_crs = layer.GetSpatialRef()
    if source_crs is None: raise ValueError('Vetor sem CRS definido; corrija no QGIS antes.')
    source_crs = source_crs.Clone(); source_crs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    target = crs(4674); transform = osr.CoordinateTransformation(source_crs, target)
    grouped = {}; repaired = []
    for f in layer:
        key = f.GetField(field)
        if key is None or not str(key).strip(): raise ValueError('MI vazio no FID ' + str(f.GetFID()))
        key = str(key).strip(); g = f.GetGeometryRef()
        if g is None or g.IsEmpty(): raise ValueError('Geometria vazia no MI ' + key)
        if ogr.GT_Flatten(g.GetGeometryType()) not in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
            raise ValueError('O vetor deve conter poligonos: MI ' + key)
        g = g.Clone()
        if not g.IsValid(): g = g.MakeValid(); repaired.append(key)
        g = polygonal(g); g.Transform(transform)
        if g.IsEmpty() or not g.IsValid(): raise ValueError('Geometria nao reparavel no MI ' + key)
        grouped[key] = grouped[key].Union(g) if key in grouped else g
    if not grouped: raise ValueError('Vetor sem poligonos.')
    names = [re.sub(r'[^A-Za-z0-9_-]', '_', k) for k in grouped]
    if len(set(names)) != len(names): raise ValueError('Valores MI produzem nomes de arquivos repetidos.')
    out = ogr.GetDriverByName('GPKG').CreateDataSource(str(destination))
    new = out.CreateLayer('mi', target, ogr.wkbMultiPolygon)
    new.CreateField(ogr.FieldDefn('MI', ogr.OFTString))
    for key, g in sorted(grouped.items()):
        f = ogr.Feature(new.GetLayerDefn()); f.SetField('MI', key); f.SetGeometry(polygonal(g)); new.CreateFeature(f)
    f = None; new = None; out = None; ds = None
    return {'mis': sorted(grouped), 'geometrias_reparadas': sorted(set(repaired))}

def search_geometry(gpkg, buffer_m):
    _, ogr, osr = geo()
    ds = ogr.Open(str(gpkg)); layer = ds.GetLayerByName('mi')
    source = crs(4674); wgs = crs(4326); metric_area = crs(6933)
    all_parts = ogr.Geometry(ogr.wkbMultiPolygon)
    for f in layer:
        g = f.GetGeometryRef().Clone(); center = g.Centroid()
        lon, lat = center.GetX(), center.GetY()
        if not (-80 < lat < 84): raise ValueError('Area fora da faixa suportada para buffer UTM.')
        zone = min(60, max(1, int((lon + 180)//6) + 1))
        code = 31960+zone if lat<0 and 18<=zone<=25 else (32700 if lat<0 else 32600)+zone
        utm = crs(code); g.Transform(osr.CoordinateTransformation(source, utm))
        if buffer_m: g = g.Buffer(buffer_m)
        g.Segmentize(1000)
        g.Transform(osr.CoordinateTransformation(utm, wgs))
        for part in polygonal(g): all_parts.AddGeometry(part)
    united = all_parts.UnionCascaded()
    metric = united.Clone(); metric.Transform(osr.CoordinateTransformation(wgs, metric_area))
    return united, metric

def fetch_items(aoi, start=None, end=None):
    e = aoi.GetEnvelope()
    params = {'collections': COLLECTION, 'bbox': ','.join(map(str,[e[0],e[2],e[1],e[3]])), 'limit': 200}
    if start or end:
        if start: dt.date.fromisoformat(start)
        if end: dt.date.fromisoformat(end)
        params['datetime'] = (start+'T00:00:00Z' if start else '..')+'/'+(end+'T23:59:59Z' if end else '..')
    url = API+'search?'+urllib.parse.urlencode(params); body=None; method='GET'
    result = {}; seen=set()
    while url:
        marker=(url, json.dumps(body,sort_keys=True),method)
        if marker in seen: raise RuntimeError('Paginacao STAC repetida; consulta interrompida.')
        seen.add(marker)
        if len(seen)>1000: raise RuntimeError('Consulta muito ampla. Restrinja as datas/area.')
        data=request_json(url,body,method)
        for item in data.get('features',[]): result[item['id']]=item
        print('Catalogo: {} cenas recebidas'.format(len(result)),flush=True)
        next_link=next((l for l in data.get('links',[]) if l.get('rel')=='next'),None)
        if not next_link: break
        url=urllib.parse.urljoin(url,next_link['href']);method=next_link.get('method','GET').upper()
        body=next_link.get('body') if method=='POST' else None
    return list(result.values())

def candidates(items, aoi_metric):
    _, ogr, osr = geo()
    transform=osr.CoordinateTransformation(crs(4326),crs(6933))
    result=[]; shapes={}
    for item in items:
        ident=item.get('id','')
        if not ID_RE.fullmatch(ident) or not item.get('geometry'): continue
        assets=item.get('assets',{});asset=assets.get('tci') or assets.get('rgb')
        if not asset or not asset.get('href'): continue
        if urllib.parse.urlparse(asset['href']).scheme not in ('https','http'): continue
        g=ogr.CreateGeometryFromJson(json.dumps(item['geometry']))
        if not g.IsValid(): g=g.MakeValid()
        g.Transform(transform);intersection=g.Intersection(aoi_metric)
        if intersection.IsEmpty() or intersection.GetArea()<=0: continue
        props=item.get('properties',{});date=(props.get('datetime') or props.get('start_datetime') or '')[:10]
        try: dt.date.fromisoformat(date)
        except ValueError: continue
        cloud=props.get('eo:cloud_cover')
        if not isinstance(cloud,(float,int)) or not 0<=cloud<=100: cloud=None
        row={'id':ident,'arquivo':ident+'.tif','data':date,'nuvens_percentual':cloud,
             'url':asset['href'],'tamanho_bytes':asset.get('file:size',asset.get('bdc:size')),
             'checksum':asset.get('checksum:multihash'),
             'previa':assets.get('thumbnail',{}).get('href'), 'geometry':item['geometry'],
             'catalogo':'https://data.inpe.br/stac/browser/collections/'+COLLECTION+'/items/'+ident}
        result.append(row);shapes[ident]=intersection
    return result,shapes

def propose(rows, shapes, aoi_metric):
    remaining=aoi_metric.Clone(); chosen=[]
    today=dt.date.today(); area=aoi_metric.GetArea()
    while not remaining.IsEmpty() and remaining.GetArea()>max(1, area*1e-8):
        options=[]
        for row in rows:
            if row['id'] in chosen:continue
            gain=shapes[row['id']].Intersection(remaining).GetArea()
            if gain<1:continue
            cloud=row['nuvens_percentual']
            quality=0.6 if cloud is None else max(.05,1-cloud/100)
            age=max(0,(today-dt.date.fromisoformat(row['data'])).days)/365.25
            score=gain*quality/(1+.15*age)
            options.append((score,row['data'],row['id']))
        if not options:break
        ident=max(options)[2];chosen.append(ident)
        remaining=remaining.Difference(shapes[ident])
    by_id={r['id']:r for r in rows}
    # Prioridade do mosaico e distinta da ordem gulosa de selecao.
    chosen.sort(key=lambda k: ((.6 if by_id[k]['nuvens_percentual'] is None else 1-by_id[k]['nuvens_percentual']/100),by_id[k]['data']),reverse=True)
    return chosen

def coverage(ids, shapes, aoi_metric):
    _,ogr,_=geo(); multi=ogr.Geometry(ogr.wkbMultiPolygon)
    for ident in ids:
        for part in polygonal(shapes[ident]):multi.AddGeometry(part)
    covered=multi.UnionCascaded() if not multi.IsEmpty() else multi
    missing=aoi_metric.Difference(covered)
    return max(0,min(1,1-missing.GetArea()/aoi_metric.GetArea())),missing

def save_selection(project, rows, ids, aoi_metric, shapes):
    if not ids or len(set(ids))!=len(ids):raise ValueError('Selecao vazia ou com cenas repetidas.')
    by_id={r['id']:r for r in rows}
    if set(ids)-set(by_id):raise ValueError('Selecao contem cenas que nao pertencem a este catalogo.')
    fraction,missing=coverage(ids,shapes,aoi_metric)
    manifest={'versao':1,'ordem':'maior prioridade primeiro','cobertura_geometrica':fraction,
              'area_sem_cobertura_catalogo_m2':missing.GetArea(),
              'cenas':[by_id[i] for i in ids]}
    atomic_json(project/'01_catalogo/selecao.json',manifest)
    (project/'01_catalogo/prioridades.txt').write_text('\n'.join(by_id[i]['arquivo'] for i in ids)+'\n',encoding='utf-8')
    (project/'01_catalogo/links_download.txt').write_text('\n'.join(by_id[i]['url'] for i in ids)+'\n',encoding='utf-8')
    _,_,osr=geo();missing.Transform(osr.CoordinateTransformation(crs(6933),crs(4326)))
    atomic_json(project/'01_catalogo/lacunas_catalogo.geojson',{'type':'FeatureCollection','features':[] if missing.IsEmpty() else [{'type':'Feature','properties':{'descricao':'Lacuna geometrica no catalogo; nao e mascara de nuvens/NoData'},'geometry':json.loads(missing.ExportToJson())}]})
    return manifest

def render_html(project, rows, selection, aoi):
    template=Path(__file__).with_name('modelo_downloads.html').read_text(encoding='utf-8')
    data={'politica_nuvens':read_json(project/'projeto.json').get('politica_nuvens'), 'titulo':project.name,'candidatas':rows,'selecionadas':[r['id'] for r in selection['cenas']],
          'cobertura':selection['cobertura_geometrica'],'area':json.loads(aoi.ExportToJson())}
    # Evita que metadados remotos fechem a tag script.
    encoded=json.dumps(data,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    page=template.replace('__DADOS_JSON__',encoded)
    (project/'01_catalogo/downloads.html').write_text(page,encoding='utf-8')
