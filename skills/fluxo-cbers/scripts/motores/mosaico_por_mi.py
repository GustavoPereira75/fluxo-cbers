#!/usr/bin/env python3
"""Mosaico RGB CBERS por MI. Requer Python com osgeo/GDAL (ex.: QGIS).

Na pasta dos TIFFs e de dadops1.gpkg:
  python mosaico_por_mi.py --planejar
  python mosaico_por_mi.py
  python mosaico_por_mi.py --mi 2767-4

Originais nunca sao alterados. Cada saida usa SIRGAS 2000 geografico (EPSG:4674),
pixel nominal de aproximadamente 2 metros, RGB + alpha, LZW/BigTIFF. Nuvens nao sao removidas automaticamente.
"""
import argparse
import hashlib
import json
import math
import re
import sys
import tempfile
from pathlib import Path

# Melhor prioridade primeiro. GDAL recebe a ordem inversa: ultima imagem vence.
PRIORIDADE = []  # Recebida do manifesto do projeto, sem cenas fixas.
PREFIXO = 'CBERS4A_WPM_PCA_RGB321_'

def argumentos():
 p=argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
 p.add_argument('pasta',nargs='?',default='.',help='Pasta dos TIFFs e do GeoPackage')
 p.add_argument('--gpkg',default='dadops1.gpkg')
 p.add_argument('--camada',default='dadops1')
 p.add_argument('--campo',default='MI')
 p.add_argument('--saida',default='mosaicos_por_MI')
 p.add_argument('--mi',action='append',help='Processar somente este MI; pode repetir')
 p.add_argument('--epsg',type=int,default=4674,help='CRS final: padrao 4674; tambem aceita CRS projetado em metros')
 p.add_argument('--resolucao',type=float,default=2.0)
 p.add_argument('--buffer',type=float,default=50.0,help='Margem externa do MI em metros (padrao: 50; zero desativa)')
 p.add_argument('--memoria',type=int,default=512,help='Memoria de warp em MB (cache adicional de 256 MB)')
 p.add_argument('--threads',type=int,default=2)
 p.add_argument('--padrao',default=PREFIXO+'*.tif')
 p.add_argument('--prioridades',help='TXT: nome do TIFF por linha, melhor primeiro')
 p.add_argument('--permitir-incompleto',action='store_true',help='Aceitar ausencia de algumas das 15 cenas')
 p.add_argument('--planejar',action='store_true',help='Listar MI/cenas sem criar rasters')
 p.add_argument('--sobrescrever',action='store_true')
 p.add_argument('--sem-piramides',action='store_true')
 return p.parse_args()

def main():
 a=argumentos()
 try:
  from osgeo import gdal,ogr,osr
 except ImportError:
  raise RuntimeError('Este Python nao possui GDAL/osgeo. Execute pelo Python do QGIS (veja EXECUTAR.txt).')
 gdal.UseExceptions();ogr.UseExceptions()
 gdal.SetCacheMax(256*1024*1024)
 if a.resolucao<=0 or a.memoria<=0 or a.threads<1:raise ValueError('Resolucao, memoria e threads devem ser positivos.')
 if not math.isfinite(a.buffer) or a.buffer<0:raise ValueError('Buffer deve ser finito e maior ou igual a zero.')
 pasta=Path(a.pasta).resolve();gpkg=Path(a.gpkg)
 if not gpkg.is_absolute():gpkg=pasta/gpkg
 out=Path(a.saida)
 if not out.is_absolute():out=pasta/out
 if not gpkg.is_file():raise FileNotFoundError(gpkg)
 files=sorted(pasta.glob(a.padrao))
 if not files:raise RuntimeError('Nenhum TIFF encontrado em '+str(pasta))
 expected=[PREFIXO+s+'.tif' for s in PRIORIDADE]
 missing=[s for s in expected if s not in {p.name for p in files}]
 if missing and not a.permitir_incompleto:
  raise RuntimeError('Faltam arquivos da lista original (mantenha os nomes):\n'+'\n'.join(missing)+'\nUse --permitir-incompleto apenas se desejar processar mesmo assim.')
 priority=expected
 if a.prioridades:
  pp=Path(a.prioridades)
  if not pp.is_absolute():pp=pasta/pp
  priority=[s.strip() for s in pp.read_text(encoding='utf-8-sig').splitlines() if s.strip() and not s.lstrip().startswith('#')]
  absent=set(priority)-{p.name for p in files}
  if absent:raise RuntimeError('Arquivos de prioridades nao encontrados: '+', '.join(sorted(absent)))
 if a.prioridades:files=[p for p in files if p.name in set(priority)]
 rank={name:n for n,name in enumerate(priority)}
 files.sort(key=lambda p:(rank.get(p.name,len(rank)),p.name),reverse=True)
 def srs(epsg):
  s=osr.SpatialReference();s.ImportFromEPSG(epsg);s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER);return s
 wgs=srs(4326)
 ds=ogr.Open(str(gpkg),0)
 if ds is None:raise RuntimeError('Nao foi possivel abrir o GeoPackage.')
 layer=ds.GetLayerByName(a.camada)
 if layer is None:raise RuntimeError('Camada nao encontrada: '+a.camada)
 if layer.GetLayerDefn().GetFieldIndex(a.campo)<0:raise RuntimeError('Campo nao encontrado: '+a.campo)
 source_srs=layer.GetSpatialRef()
 if source_srs is None:raise RuntimeError('Camada sem CRS.')
 source_srs=source_srs.Clone();source_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
 groups={}
 for f in layer:
  value=f.GetField(a.campo)
  if value is None or not str(value).strip():raise RuntimeError('Feicao sem MI: FID '+str(f.GetFID()))
  mi=str(value).strip()
  if a.mi and mi not in a.mi:continue
  geom=f.GetGeometryRef()
  if geom is None or geom.IsEmpty():raise RuntimeError('Geometria vazia em '+mi)
  g=geom.Clone();g.AssignSpatialReference(source_srs)
  if not g.IsValid():raise RuntimeError('Geometria invalida em '+mi+'; corrija antes de processar.')
  groups[mi]=groups[mi].Union(g) if mi in groups else g
 if a.mi and set(a.mi)-set(groups):raise RuntimeError('MI nao encontrado: '+', '.join(set(a.mi)-set(groups)))
 if not groups:raise RuntimeError('Nenhum MI para processar.')
 rasters=[]
 for path in files:
  r=gdal.Open(str(path))
  if r is None or r.RasterCount!=3:raise RuntimeError('Esperado TIFF RGB de 3 bandas: '+str(path))
  if any(r.GetRasterBand(k).DataType!=gdal.GDT_Byte for k in (1,2,3)):raise RuntimeError('Esperado RGB de 8 bits: '+str(path))
  rs=osr.SpatialReference();rs.ImportFromWkt(r.GetProjection());rs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
  gt=r.GetGeoTransform();ring=ogr.Geometry(ogr.wkbLinearRing)
  for x,y in [(0,0),(r.RasterXSize,0),(r.RasterXSize,r.RasterYSize),(0,r.RasterYSize),(0,0)]:
   ring.AddPoint_2D(gt[0]+x*gt[1]+y*gt[2],gt[3]+x*gt[4]+y*gt[5])
  footprint=ogr.Geometry(ogr.wkbPolygon);footprint.AddGeometry(ring)
  # Densifica antes de reprojetar; retangulo inclui NoData, tratado pelo warp.
  env=footprint.GetEnvelope();footprint.Segmentize(max(env[1]-env[0],env[3]-env[2])/50)
  footprint.Transform(osr.CoordinateTransformation(rs,source_srs))
  rasters.append((path,footprint));r=None
 plans=[];names=set();cut_geometries={}
 for mi,g in sorted(groups.items()):
  center=g.Centroid();center.Transform(osr.CoordinateTransformation(source_srs,wgs))
  zone=int(math.floor((center.GetX()+180)/6))+1
  epsg=a.epsg
  if epsg==4674:
   buffer_epsg=31960+zone if center.GetY()<0 and 18<=zone<=25 else (32700 if center.GetY()<0 else 32600)+zone
  else:buffer_epsg=epsg
  target=srs(buffer_epsg)
  if not target.IsProjected() or abs(target.GetLinearUnits()-1)>1e-8:raise RuntimeError('--epsg deve usar coordenadas projetadas em metros.')
  g2=g.Clone();g2.Transform(osr.CoordinateTransformation(source_srs,target))
  if a.buffer>0:g2=g2.Buffer(a.buffer)
  if g2.IsEmpty() or not g2.IsValid():raise RuntimeError('Recorte com buffer invalido no MI '+mi)
  cut_geometries[mi]=g2
  # Inclui tambem cenas que cobrem apenas a margem externa acrescentada.
  candidates=[]
  for path,foot in rasters:
   projected=foot.Clone();projected.Transform(osr.CoordinateTransformation(source_srs,target))
   if projected.Intersects(g2):candidates.append(str(path))
  if not candidates:raise RuntimeError('Nenhuma cena intersecta o MI '+mi)
  name='MI_'+re.sub(r'[^A-Za-z0-9_-]','_',mi)+'.tif'
  if name in names:raise RuntimeError('Nomes de MI conflitantes: '+mi)
  names.add(name)
  final_srs=srs(epsg)
  rx=ry=a.resolucao
  if epsg==4674:
   # Metros por grau no elipsoide GRS80, na latitude central do MI.
   lat=math.radians(center.GetY());major=final_srs.GetSemiMajor();flattening=1/final_srs.GetInvFlattening()
   e2=flattening*(2-flattening);d=1-e2*math.sin(lat)**2
   meridian=major*(1-e2)/d**1.5;normal=major/math.sqrt(d)
   rx=a.resolucao/(math.pi/180*normal*math.cos(lat))
   ry=a.resolucao/(math.pi/180*meridian)
  extent=g2.Clone();extent.Transform(osr.CoordinateTransformation(target,final_srs))
  env=extent.GetEnvelope();pixels=math.ceil((env[1]-env[0])/rx)*math.ceil((env[3]-env[2])/ry)
  signature=hashlib.sha256(json.dumps([mi,g2.ExportToWkt(),epsg,a.resolucao,a.buffer,a.memoria,a.threads,[(p,Path(p).stat().st_size,Path(p).stat().st_mtime_ns)for p in candidates],not a.sem_piramides,'v4-geografico-buffer-alpha-only-near'],sort_keys=True).encode()).hexdigest()
  plans.append(dict(mi=mi,arquivo=name,epsg=epsg,epsg_buffer=buffer_epsg,resolucao_x=rx,resolucao_y=ry,buffer_m=a.buffer,cenas=candidates,pixels=pixels,assinatura=signature))
  print('MI {}: EPSG:{} | buffer {} m | {} cenas | {:.2f} GB RGB+alpha sem compressao'.format(mi,epsg,a.buffer,len(candidates),pixels*4/1e9),flush=True)
 print('\n{} MIs. Originais preservados. Nuvens e diferencas de cor permanecem.'.format(len(plans)),flush=True)
 if a.planejar:return 0
 out.mkdir(parents=True,exist_ok=True)
 (out/'plano.json').write_text(json.dumps(plans,ensure_ascii=False,indent=2),encoding='utf-8')
 log=[]
 with tempfile.TemporaryDirectory(prefix='cbers_mi_') as tmp:
  cutpath=str(Path(tmp)/'corte.gpkg')
  for n,plan in enumerate(plans,1):
   dest=out/plan['arquivo'];part=out/(dest.stem+'.parcial.tif')
   try:
    if dest.exists() and not a.sobrescrever:
     old=gdal.Open(str(dest));ok=old.GetMetadataItem('PROCESSAMENTO_ASSINATURA')==plan['assinatura'];old=None
     if not ok:raise RuntimeError('Saida existente de outra configuracao. Use --sobrescrever ou outra --saida.')
     print('Ja concluido: '+dest.name,flush=True);log.append(dict(mi=plan['mi'],status='ja_concluido'))
     (out/'relatorio.json').write_text(json.dumps(log,ensure_ascii=False,indent=2),encoding='utf-8')
     continue
    if Path(cutpath).exists():ogr.GetDriverByName('GPKG').DeleteDataSource(cutpath)
    cut=ogr.GetDriverByName('GPKG').CreateDataSource(cutpath);cl=cut.CreateLayer('corte',srs(plan['epsg_buffer']),ogr.wkbUnknown)
    feat=ogr.Feature(cl.GetLayerDefn());feat.SetGeometry(cut_geometries[plan['mi']]);cl.CreateFeature(feat);feat=None;cl=None;cut=None
    if part.exists():part.unlink()
    print('\n[{}/{}] {}'.format(n,len(plans),dest.name),flush=True)
    progress=[-1]
    def callback(frac,message,data):
     tick=int(frac*10)
     if tick>progress[0]:print('  {}%'.format(min(tick*10,100)),flush=True);progress[0]=tick
     return 1
    result=gdal.Warp(str(part),plan['cenas'],options=gdal.WarpOptions(
     format='GTiff',dstSRS='EPSG:'+str(plan['epsg']),xRes=plan['resolucao_x'],yRes=plan['resolucao_y'],
     targetAlignedPixels=True,cutlineDSName=cutpath,cutlineLayer='corte',cropToCutline=True,
     srcNodata='0 0 0',dstNodata=0,dstAlpha=True,resampleAlg='near',outputType=gdal.GDT_Byte,
     warpMemoryLimit=a.memoria,multithread=True,warpOptions=['NUM_THREADS='+str(a.threads),'UNIFIED_SRC_NODATA=YES'],
     creationOptions=['TILED=YES','BLOCKXSIZE=512','BLOCKYSIZE=512','COMPRESS=LZW','PREDICTOR=2','BIGTIFF=YES','NUM_THREADS='+str(a.threads)],callback=callback))
    if result is None:raise RuntimeError('GDAL nao gerou a saida.')
    # Zero isolado em R, G ou B e uma cor valida. A validade do pixel inteiro
    # ja foi calculada pelo warp (UNIFIED_SRC_NODATA=YES) e esta no alpha.
    # Manter NoData=0 nas bandas RGB faria alguns leitores ocultarem essas cores.
    for band,interpretation in enumerate([gdal.GCI_RedBand,gdal.GCI_GreenBand,gdal.GCI_BlueBand,gdal.GCI_AlphaBand],1):
     result.GetRasterBand(band).DeleteNoDataValue()
     result.GetRasterBand(band).SetColorInterpretation(interpretation)
    if not a.sem_piramides:
     print('  Criando piramides...',flush=True)
     result.BuildOverviews('NEAREST',[2,4,8,16,32])
    result.SetMetadataItem('PROCESSAMENTO_ASSINATURA',plan['assinatura']);result.SetMetadataItem('MI',plan['mi'])
    result.SetMetadataItem('BUFFER_MI_METROS',str(plan['buffer_m']))
    result.SetMetadataItem('RECORTE_WKT',cut_geometries[plan['mi']].ExportToWkt())
    result.SetMetadataItem('RECORTE_EPSG',str(plan['epsg_buffer']))
    result.SetMetadataItem('RESOLUCAO_NOMINAL_METROS',str(a.resolucao))
    result.SetMetadataItem('FONTES_ORDEM_BAIXA_PARA_ALTA',json.dumps([Path(p).name for p in plan['cenas']]))
    result.FlushCache();result=None
    check=gdal.Open(str(part))
    if check.RasterCount!=4 or check.RasterXSize<1:raise RuntimeError('Saida invalida.')
    actual=osr.SpatialReference();actual.ImportFromWkt(check.GetProjection());actual.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    if not actual.IsSame(srs(plan['epsg'])):raise RuntimeError('CRS final incorreto.')
    check=None;part.replace(dest)
    log.append(dict(mi=plan['mi'],status='concluido',arquivo=str(dest)))
   except Exception as exc:
    print('ERRO em {}: {}'.format(plan['mi'],exc),flush=True);log.append(dict(mi=plan['mi'],status='erro',erro=str(exc)))
   (out/'relatorio.json').write_text(json.dumps(log,ensure_ascii=False,indent=2),encoding='utf-8')
 return 1 if any(x['status']=='erro' for x in log) else 0

if __name__=='__main__':
 try:sys.exit(main())
 except Exception as exc:print('ERRO: '+str(exc),file=sys.stderr);sys.exit(1)
