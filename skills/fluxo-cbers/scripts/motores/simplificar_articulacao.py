"""Simplifica um GeoPackage de articulacao existente sem reler os TIFFs."""
import argparse,json,math,sys,tempfile
from pathlib import Path

def main():
 from osgeo import ogr,osr
 ogr.UseExceptions()
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('gpkg');p.add_argument('--tolerancia',type=float,default=10,help='Metros; padrao 10')
 p.add_argument('--faixas',action='store_true',help='Esquema de faixas: remove buracos e fragmentos; usa a moldura do MI')
 p.add_argument('--area-minima',type=float,default=1000,help='Area minima do componente principal em m2 no modo faixas')
 p.add_argument('--saida');p.add_argument('--sobrescrever',action='store_true')
 a=p.parse_args()
 if not math.isfinite(a.area_minima) or a.area_minima<0:raise ValueError('Area minima invalida')
 if not math.isfinite(a.tolerancia) or a.tolerancia<0:raise ValueError('Tolerancia invalida')
 src=Path(a.gpkg).resolve();dest=Path(a.saida).resolve() if a.saida else src.with_name(src.stem+('_faixas.gpkg' if a.faixas else '_simplificada.gpkg'))
 if src==dest:raise ValueError('Use uma saida diferente da entrada')
 if dest.exists() and not a.sobrescrever:raise ValueError('Saida existente; use --sobrescrever')
 def srs(n):
  s=osr.SpatialReference();s.ImportFromEPSG(n);s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER);return s
 def poly(g):
  out=ogr.Geometry(ogr.wkbMultiPolygon)
  def add(q):
   if ogr.GT_Flatten(q.GetGeometryType())==ogr.wkbPolygon:out.AddGeometry(q)
   else:
    for i in range(q.GetGeometryCount()):add(q.GetGeometryRef(i))
  if g is not None and not g.IsEmpty():add(g)
  if not out.IsEmpty() and not out.IsValid():return poly(out.MakeValid())
  return out
 def union(gs):
  multi=ogr.Geometry(ogr.wkbMultiPolygon)
  for g in gs:
   fixed=poly(g)
   for part in fixed:multi.AddGeometry(part)
  return poly(multi.UnionCascaded()) if not multi.IsEmpty() else multi
 def vertices(g):return g.GetPointCount()+sum(vertices(g.GetGeometryRef(i)) for i in range(g.GetGeometryCount()))
 ds=ogr.Open(str(src),0)
 if ds is None:raise ValueError('GeoPackage nao encontrado')
 layer=ds.GetLayerByName('edicao_articulacao_imagem_a')
 if layer is None:raise ValueError('Camada de articulacao nao encontrada')
 source=layer.GetSpatialRef().Clone();source.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
 frames={}
 if a.faixas:
  frame_layer=ds.GetLayerByName('molduras_mi')
  if frame_layer is None:raise ValueError('Modo faixas exige molduras_mi; use o GeoPackage original da articulacao')
  frame_srs=frame_layer.GetSpatialRef().Clone();frame_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
  for feature in frame_layer:
   q=poly(feature.GetGeometryRef());q.Transform(osr.CoordinateTransformation(frame_srs,source))
   frames.setdefault(str(feature['MI']),[]).append(q)
  feature=None;frame_layer=None
 groups={};stats=[]
 for f in layer:
  key=str(f['MI']);num=int(f['num_art'])
  groups.setdefault(key,{}).setdefault(num,[]).append((f.items(),f.GetGeometryRef().Clone()))
 dest.parent.mkdir(parents=True,exist_ok=True)
 out=None;new=None;legend=None;f=None
 temporary=tempfile.TemporaryDirectory(prefix='simplificar_',dir=str(dest.parent))
 try:
  temp=temporary.name
  path=Path(temp)/'resultado.gpkg';out=ogr.GetDriverByName('GPKG').CreateDataSource(str(path))
  for other in ds:
   if other.GetName()!='edicao_articulacao_imagem_a' and not (a.faixas and other.GetName()=='lacunas_sem_imagem'):out.CopyLayer(other,other.GetName())
  new=out.CreateLayer('edicao_articulacao_imagem_a',source,ogr.wkbMultiPolygon)
  for field in layer.schema:new.CreateField(field)
  area_updates={};next_id=0;frame_updates={}
  for mi,parts in sorted(groups.items()):
   print('Simplificando MI '+mi,flush=True)
   center=next(iter(parts.values()))[0][1].Centroid();center.Transform(osr.CoordinateTransformation(source,srs(4326)))
   zone=int((center.GetX()+180)//6)+1
   metric=srs(31960+zone if center.GetY()<0 and 18<=zone<=25 else (32700 if center.GetY()<0 else 32600)+zone)
   forward=osr.CoordinateTransformation(source,metric);back=osr.CoordinateTransformation(metric,source)
   originals={};before=0
   for num,records in parts.items():
    gs=[]
    for attrs,g in records:
     before+=vertices(g);q=poly(g);q.Transform(forward);gs.append(q)
    originals[num]=union(gs)
   domain=union(list(originals.values()))
   candidates=originals
   if a.faixas:
    if mi not in frames:raise ValueError('Moldura nao encontrada: '+mi)
    domain=union(frames[mi]);domain.Transform(forward);domain=poly(domain)
    candidates={};principal={}
    for num,g in originals.items():
     components=[part.Clone() for part in g]
     if not components:continue
     largest=max(components,key=lambda q:q.GetArea())
     principal[num]=largest
     if largest.GetArea()>=a.area_minima:candidates[num]=poly(largest.ConvexHull())
    if not candidates and principal:
     num=max(principal,key=lambda n:principal[n].GetArea());candidates[num]=poly(principal[num].ConvexHull())
    # Envoltoria convexa do componente principal: esquema das faixas,
    # sem copiar os furos/ilhas da mascara raster. Recortada pelo MI.
   remaining=domain.Clone();result={}
   # Prioridade alta primeiro. A ultima fonte recebe o complemento, de modo
   # que ambos os lados de cada divisa compartilhem a mesma linha.
   order=sorted(candidates)
   for num in order[:-1]:
    candidate=poly(candidates[num].SimplifyPreserveTopology(a.tolerancia))
    region=poly(candidate.Intersection(remaining))
    if region.IsEmpty() and a.faixas:continue
    if region.IsEmpty():raise ValueError('Simplificacao eliminaria uma cena; reduza --tolerancia')
    result[num]=region;remaining=poly(remaining.Difference(region))
   if order and not remaining.IsEmpty():result[order[-1]]=remaining
   if any(g.IsEmpty() or not g.IsValid() for g in result.values()):raise ValueError('Resultado invalido; reduza a tolerancia')
   total=union(list(result.values()))
   residual=domain.SymmetricDifference(total).GetArea()
   overlap=sum(g.GetArea() for g in result.values())-total.GetArea()
   if residual>0.01 or overlap>0.01:raise ValueError('Falha na verificacao topologica do MI '+mi)
   after=0;changed=0
   out.StartTransaction()
   for num,g in result.items():
    attrs=dict(parts[num][0][0]);area=g.GetArea();changed+=g.SymmetricDifference(originals[num]).GetArea()
    old_area=sum(float(record[0].get('area_m2') or 0) for record in parts[num]);old_pct=sum(float(record[0].get('pct_mi') or 0) for record in parts[num])
    pct=100*area/domain.GetArea() if a.faixas else (area*old_pct/old_area if old_area else 0)
    attrs.update(area_otf=area,area_m2=area,pct_mi=pct)
    attrs['observacao']='Articulacao cartografica simplificada em {} m; nao e limite exato pixel a pixel. Cobertura total e lacunas preservadas.'.format(a.tolerancia)
    if a.faixas:attrs['observacao']='Esquema de faixas por envoltoria convexa do componente principal; furos e fragmentos omitidos. Nao representa cobertura pixel a pixel.'
    next_id+=1;attrs['id']=next_id;g.Transform(back);g=poly(g)
    if not g.IsValid():raise ValueError('Geometria invalida apos reprojecao')
    after+=vertices(g);f=ogr.Feature(new.GetLayerDefn());f.SetGeometry(g)
    for k,v in attrs.items():
     if k.lower()!='fid' and v is not None and new.GetLayerDefn().GetFieldIndex(k)>=0:f.SetField(k,v)
    new.CreateFeature(f);f=None
    area_updates[(mi,num)]=(area,pct)
   out.CommitTransaction()
   frame_updates[mi]=len(result)
   stats.append(dict(MI=mi,modo='faixas' if a.faixas else 'detalhado',cenas_omitidas=sorted(set(originals)-set(result)),tolerancia_m=a.tolerancia,vertices_antes=before,vertices_depois=after,area_diferenca_simetrica_somada_m2=changed,area_mudou_fonte_m2=None if a.faixas else changed/2,erro_cobertura_m2=residual,sobreposicao_m2=max(0,overlap)))
  legend=out.GetLayerByName('legenda_imagens')
  if legend:
   for f in legend:
    values=area_updates.get((str(f['MI']),int(f['num_art'])))
    if not values and a.faixas:legend.DeleteFeature(f.GetFID());continue
    if values:f.SetField('area_m2',values[0]);f.SetField('pct_mi',values[1]);legend.SetFeature(f)
  f=None;legend=None
  if a.faixas:
   frame_layer=out.GetLayerByName('molduras_mi')
   for f in frame_layer:
    if str(f['MI']) in frame_updates:
     f.SetField('n_imagens',frame_updates[str(f['MI'])]);frame_layer.SetFeature(f)
   f=None;frame_layer=None
  new=None;out=None
  path.replace(dest)
 finally:
  f=None;legend=None;frame_layer=None;new=None;out=None;layer=None;ds=None
  temporary.cleanup()
 dest.with_suffix('.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
 print('PRONTO: '+str(dest),flush=True)
 return 0

if __name__=='__main__':
 try:sys.exit(main())
 except Exception as e:print('ERRO: '+str(e),file=sys.stderr);sys.exit(1)
