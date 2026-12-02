#!/usr/bin/env python3
"""Gera articulacao das cenas efetivamente usadas nos mosaicos RGB, por MI.

Requer osgeo/GDAL e numpy (incluidos no Python do QGIS).
Execute na pasta das 15 cenas e de dadops1.gpkg, apos gerar os mosaicos:
  python gerar_articulacao_por_mi.py
  python gerar_articulacao_por_mi.py --mi 2767-4

Le a prioridade gravada nos TIFFs pelo mosaico_por_mi.py. Reconstroi as
contribuicoes na grade de cada mosaico e confere RGB e alpha pixel a pixel.
Nao inventa uma articulacao para mosaicos cujas fontes nao sejam reproduziveis.
"""
import argparse
import datetime
import json
import re
import sys
import tempfile
from pathlib import Path

def main():
 from osgeo import gdal,ogr,osr
 import numpy as np
 gdal.UseExceptions();ogr.UseExceptions();gdal.SetCacheMax(256*1024*1024)
 p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 p.add_argument('pasta',nargs='?',default='.')
 p.add_argument('--mosaicos',default='mosaicos_por_MI')
 p.add_argument('--gpkg',default='dadops1.gpkg')
 p.add_argument('--camada',default='dadops1')
 p.add_argument('--campo',default='MI')
 p.add_argument('--mi',action='append')
 p.add_argument('--saida',help='GPKG de saida (padrao articulacao_projeto.gpkg)')
 p.add_argument('--sobrescrever',action='store_true')
 p.add_argument('--memoria-warp',type=int,default=512,help='Mesmo --memoria usado no mosaico (padrao 512 MB)')
 p.add_argument('--threads-warp',type=int,default=2,help='Mesmo --threads usado no mosaico (padrao 2)')
 a=p.parse_args();base=Path(a.pasta).resolve()
 if a.memoria_warp<=0 or a.threads_warp<1:raise ValueError('Memoria e threads devem ser positivos.')
 def resolve(s):
  q=Path(s);return q if q.is_absolute() else base/q
 folder=resolve(a.mosaicos);gpkg=resolve(a.gpkg)
 suffix='_MI_'+re.sub(r'[^A-Za-z0-9_-]','_',a.mi[0]) if a.mi and len(a.mi)==1 else '_projeto'
 output=resolve(a.saida or ('articulacao'+suffix+'.gpkg'))
 if output==gpkg:raise RuntimeError('A saida nao pode substituir o GeoPackage de entrada.')
 if output.exists() and not a.sobrescrever:raise RuntimeError('Saida existente. Use --sobrescrever ou outra --saida: '+str(output))
 output.parent.mkdir(parents=True,exist_ok=True)
 def crs(code):
  s=osr.SpatialReference();s.ImportFromEPSG(code);s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER);return s
 target=crs(4674)
 vec=ogr.Open(str(gpkg),0)
 if vec is None:raise RuntimeError('GeoPackage nao encontrado: '+str(gpkg))
 layer=vec.GetLayerByName(a.camada)
 if layer is None or layer.GetLayerDefn().GetFieldIndex(a.campo)<0:raise RuntimeError('Confira camada e campo MI.')
 vs=layer.GetSpatialRef()
 if vs is None:raise RuntimeError('Molduras sem CRS.')
 vs=vs.Clone();vs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
 groups={}
 for f in layer:
  value=f.GetField(a.campo)
  if value is None:raise RuntimeError('Moldura com MI vazio.')
  mi=str(value).strip()
  if a.mi and mi not in a.mi:continue
  g=f.GetGeometryRef()
  if g is None or g.IsEmpty() or not g.IsValid():raise RuntimeError('Moldura invalida: '+mi)
  g=g.Clone();g.AssignSpatialReference(vs);groups[mi]=groups[mi].Union(g) if mi in groups else g
 if not groups:raise RuntimeError('Nenhum MI selecionado.')
 if a.mi and set(a.mi)-set(groups):raise RuntimeError('MI inexistente: '+str(set(a.mi)-set(groups)))
 # Prefere a copia com metadados corrigidos, se houver ambas.
 products={}
 for path in sorted(folder.glob('MI_*.tif')):
  if '.parcial' in path.stem:continue
  ds=gdal.Open(str(path));mi=ds.GetMetadataItem('MI');ds=None
  if mi in groups:
   if mi not in products or path.stem.endswith('_corrigido'):products[mi]=path
 missing=set(groups)-set(products)
 if missing:raise RuntimeError('Gere primeiro os mosaicos destes MIs, ou use --mi: '+', '.join(sorted(missing)))
 schema=[('id',ogr.OFTInteger64),('nome_sensor',ogr.OFTString),('nome_abrev_sensor',ogr.OFTString),('data',ogr.OFTDate),('tipo',ogr.OFTString),('plataforma',ogr.OFTString),('resolucao',ogr.OFTReal),('bandas',ogr.OFTString),('nivel_produto',ogr.OFTString),('observacao',ogr.OFTString),('area_otf',ogr.OFTReal),('MI',ogr.OFTString),('num_art',ogr.OFTInteger),('cena_id',ogr.OFTString),('orbita',ogr.OFTString),('ponto',ogr.OFTString),('arquivo',ogr.OFTString),('epsg_orto',ogr.OFTString),('area_m2',ogr.OFTReal),('pct_mi',ogr.OFTReal),('rotulo',ogr.OFTString)]
 def fields(lyr,defs):
  for name,typ in defs:lyr.CreateField(ogr.FieldDefn(name,typ))
 def polygonal(g):
  multi=ogr.Geometry(ogr.wkbMultiPolygon)
  def add(q):
   if ogr.GT_Flatten(q.GetGeometryType())==ogr.wkbPolygon:multi.AddGeometry(q)
   else:
    for j in range(q.GetGeometryCount()):add(q.GetGeometryRef(j))
  add(g);return multi
 def write(lyr,g,attrs):
  feature=ogr.Feature(lyr.GetLayerDefn())
  if g is not None:feature.SetGeometry(g)
  for k,v in attrs.items():
   if v is not None:feature.SetField(k,v)
  lyr.CreateFeature(feature)
 summary=[];feature_id=0
 with tempfile.TemporaryDirectory(prefix='articulacao_',dir=str(output.parent)) as tmpname:
  tmp=Path(tmpname)
  out=art=gaps=frames=legend=pl=poly=ids=mi_mask=mosaic=cut=cl=vrt=None
  sources=[]
  try:
   out=ogr.GetDriverByName('GPKG').CreateDataSource(str(tmp/'resultado.gpkg'))
   art=out.CreateLayer('edicao_articulacao_imagem_a',target,ogr.wkbMultiPolygon);fields(art,schema)
   gaps=out.CreateLayer('lacunas_sem_imagem',target,ogr.wkbMultiPolygon);fields(gaps,[('MI',ogr.OFTString),('area_m2',ogr.OFTReal),('observacao',ogr.OFTString)])
   frames=out.CreateLayer('molduras_mi',target,ogr.wkbMultiPolygon);fields(frames,[('MI',ogr.OFTString),('n_imagens',ogr.OFTInteger),('area_m2',ogr.OFTReal),('area_sem_imagem_m2',ogr.OFTReal)])
   legend=out.CreateLayer('legenda_imagens',None,ogr.wkbNone);fields(legend,[('MI',ogr.OFTString),('num_art',ogr.OFTInteger),('cena_id',ogr.OFTString),('data',ogr.OFTDate),('rotulo',ogr.OFTString),('area_m2',ogr.OFTReal),('pct_mi',ogr.OFTReal)])
   for sequence,(mi,geometry) in enumerate(sorted(groups.items()),1):
    print('\n[{}/{}] MI {}'.format(sequence,len(groups),mi),flush=True)
    mosaic=gdal.Open(str(products[mi]));names=json.loads(mosaic.GetMetadataItem('FONTES_ORDEM_BAIXA_PARA_ALTA') or '[]')
    if not names:raise RuntimeError('Mosaico sem metadados de fontes: '+str(products[mi]))
    if len(names)>65534:raise RuntimeError('Quantidade de fontes excessiva.')
    if mosaic.RasterCount!=4 or mosaic.GetRasterBand(4).GetColorInterpretation()!=gdal.GCI_AlphaBand:raise RuntimeError('Mosaico sem banda alpha: '+str(products[mi]))
    gt=mosaic.GetGeoTransform();width=mosaic.RasterXSize;height=mosaic.RasterYSize
    if gt[2]!=0 or gt[4]!=0 or gt[1]<=0 or gt[5]>=0:raise RuntimeError('Grade rotacionada nao suportada.')
    ms=osr.SpatialReference();ms.ImportFromWkt(mosaic.GetProjection());ms.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    metric=ms
    if ms.IsGeographic():
     code=mosaic.GetMetadataItem('RECORTE_EPSG')
     if not code:raise RuntimeError('Mosaico geografico sem RECORTE_EPSG para calculo metrico.')
     metric=crs(int(code))
    if not metric.IsProjected() or abs(metric.GetLinearUnits()-1)>1e-8:raise RuntimeError('CRS de calculo deve estar projetado em metros.')
    to_metric=osr.CoordinateTransformation(ms,metric)
    epsg=ms.GetAuthorityCode(None) or 'CRS projetado do mosaico'
    mg=geometry.Clone();mg.Transform(osr.CoordinateTransformation(vs,ms));area_geom=mg.Clone();area_geom.Transform(to_metric);mi_area=area_geom.GetArea()
    bounds=[gt[0],gt[3]+height*gt[5],gt[0]+width*gt[1],gt[3]]
    cutpath=tmp/'corte.gpkg'
    if cutpath.exists():ogr.GetDriverByName('GPKG').DeleteDataSource(str(cutpath))
    cut=ogr.GetDriverByName('GPKG').CreateDataSource(str(cutpath));cl=cut.CreateLayer('corte',vs,ogr.wkbUnknown);write(cl,geometry,{});cl=None;cut=None
    source_cutpath=cutpath
    recorded_cut=mosaic.GetMetadataItem('RECORTE_WKT')
    if recorded_cut:
     source_cutpath=tmp/'recorte_mosaico.gpkg'
     if source_cutpath.exists():ogr.GetDriverByName('GPKG').DeleteDataSource(str(source_cutpath))
     cs=crs(int(mosaic.GetMetadataItem('RECORTE_EPSG')))
     cut=ogr.GetDriverByName('GPKG').CreateDataSource(str(source_cutpath));cl=cut.CreateLayer('corte',cs,ogr.wkbUnknown)
     write(cl,ogr.CreateGeometryFromWkt(recorded_cut),{});cl=None;cut=None
    sources=[];metadata={}
    for code,name in enumerate(names,1):
     path=base/Path(name).name
     if not path.exists():raise FileNotFoundError('Cena original necessaria: '+str(path))
     match=re.fullmatch(r'CBERS4A_WPM_PCA_RGB321_(\d{8})_(\d+)_(\d+)\.tif',path.name,re.I)
     if not match:raise RuntimeError('Nome de cena nao reconhecido: '+path.name)
     date=datetime.datetime.strptime(match[1],'%Y%m%d').date().isoformat()
     metadata[code]={'date':date,'orbita':match[2],'ponto':match[3],'path':path,'id':path.stem}
     # A aproximacao de coordenadas do GDAL depende dos blocos de warp.
     # Um WarpedVRT lido em janelas 512x512 NAO reproduz o warp GTiff original.
     # Materializa cada cena com a mesma grade, memoria e blocos do mosaico.
     print('  Reprojetando fonte {}/{}: {}'.format(code,len(names),path.name),flush=True)
     vrt=gdal.Warp(str(tmp/('fonte_'+str(code)+'.tif')),str(path),options=gdal.WarpOptions(format='GTiff',dstSRS=ms.ExportToWkt(),outputBounds=bounds,width=width,height=height,cutlineDSName=str(source_cutpath),cutlineLayer='corte',srcNodata='0 0 0',dstNodata=0,dstAlpha=True,resampleAlg='near',outputType=gdal.GDT_Byte,warpMemoryLimit=a.memoria_warp,multithread=True,warpOptions=['NUM_THREADS='+str(a.threads_warp),'UNIFIED_SRC_NODATA=YES'],creationOptions=['TILED=YES','BLOCKXSIZE=512','BLOCKYSIZE=512','COMPRESS=LZW','PREDICTOR=2','BIGTIFF=YES','NUM_THREADS='+str(a.threads_warp)]))
     vrt.FlushCache()
     sources.append(vrt)
    ids=gdal.GetDriverByName('GTiff').Create(str(tmp/'fontes.tif'),width,height,1,gdal.GDT_UInt16,options=['TILED=YES','COMPRESS=LZW','BIGTIFF=IF_SAFER']);ids.SetGeoTransform(gt);ids.SetProjection(ms.ExportToWkt());ids.GetRasterBand(1).SetNoDataValue(0)
    mi_mask=gdal.GetDriverByName('GTiff').Create(str(tmp/'moldura.tif'),width,height,1,gdal.GDT_Byte,options=['TILED=YES','COMPRESS=LZW']);mi_mask.SetGeoTransform(gt);mi_mask.SetProjection(ms.ExportToWkt())
    gdal.Rasterize(mi_mask,str(cutpath),burnValues=[1])
    # Sem interpolar valores de identidade: deriva-os das mascaras RGB do mesmo warp.
    counts={};alpha_disagreement=0;rgb_disagreement=0;blocks=0;total=((width+511)//512)*((height+511)//512)
    for y in range(0,height,512):
     for x in range(0,width,512):
      w=min(512,width-x);h=min(512,height-y);final=mosaic.ReadAsArray(x,y,w,h);owner=np.zeros((h,w),np.uint16);reproduced=np.zeros((3,h,w),np.uint8)
      for code,vrt in enumerate(sources,1):
       part=vrt.ReadAsArray(x,y,w,h);valid=part[3]>0;owner[valid]=code;reproduced[:,valid]=part[:3,valid]
      opaque=final[3]>0
      alpha_disagreement+=int(np.count_nonzero((owner>0)!=opaque))
      rgb_disagreement+=int(np.count_nonzero(opaque & np.any(reproduced!=final[:3],axis=0)))
      owner[~opaque]=0
      owner[mi_mask.GetRasterBand(1).ReadAsArray(x,y,w,h)==0]=0
      ids.GetRasterBand(1).WriteArray(owner,x,y)
      u,c=np.unique(owner,return_counts=True)
      for v,n in zip(u,c):counts[int(v)]=counts.get(int(v),0)+int(n)
      blocks+=1
     print('  Conferencia de fontes: {:.0f}%'.format(100*blocks/total),flush=True)
    sources.clear();vrt=None;ids.FlushCache()
    for temporary_source in tmp.glob('fonte_*.tif'):temporary_source.unlink()
    if alpha_disagreement or rgb_disagreement:
     raise RuntimeError('MI {}: fontes nao reproduzem o mosaico ({} pixels alpha, {} RGB). Nenhuma articulacao final publicada. Confira fontes/edicoes, copias *_corrigido antigas, versao GDAL e --memoria-warp/--threads-warp iguais aos do mosaico.'.format(mi,alpha_disagreement,rgb_disagreement))
    used=sorted((code for code,n in counts.items() if code and n),reverse=True)
    numbering={code:j+1 for j,code in enumerate(used)};areas={code:0.0 for code in used};gap_area=0
    print('  {} imagens realmente utilizadas. Vetorizando...'.format(len(used)),flush=True)
    poly_path=tmp/'poligonos.gpkg'
    if poly_path.exists():ogr.GetDriverByName('GPKG').DeleteDataSource(str(poly_path))
    poly=ogr.GetDriverByName('GPKG').CreateDataSource(str(poly_path));pl=poly.CreateLayer('partes',ms,ogr.wkbPolygon);fields(pl,[('fonte',ogr.OFTInteger)])
    gdal.Polygonize(ids.GetRasterBand(1),mi_mask.GetRasterBand(1),pl,0,[])
    to_target=osr.CoordinateTransformation(ms,target)
    out.StartTransaction()
    for f in pl:
     code=f.GetField('fonte');pixel_geom=f.GetGeometryRef().Clone()
     if not pixel_geom.IsValid():pixel_geom=pixel_geom.MakeValid()
     geom=pixel_geom.Intersection(mg)
     if geom is None or geom.IsEmpty():continue
     if not geom.IsValid():geom=geom.MakeValid()
     geom=polygonal(geom)
     if geom.IsEmpty() or geom.GetArea()<=0:continue
     area_geom=geom.Clone();area_geom.Transform(to_metric);area=area_geom.GetArea();geom.Transform(to_target)
     if code==0:
      gap_area+=area;write(gaps,geom,{'MI':mi,'area_m2':area,'observacao':'Sem pixel valido no mosaico; nao atribuida a nenhuma cena.'});continue
     md=metadata[code];num=numbering[code];feature_id+=1;areas[code]+=area
     label='{} - CBERS-4A/WPM [{}] - {}/{}'.format(num,md['date'],md['orbita'],md['ponto'])
     write(art,geom,{'id':feature_id,'nome_sensor':'Wide Swath Panchromatic and Multispectral Camera','nome_abrev_sensor':'WPM','data':md['date'],'tipo':'Imagem orbital optica','plataforma':'CBERS-4A','resolucao':float(mosaic.GetMetadataItem('RESOLUCAO_NOMINAL_METROS') or abs(gt[1])),'bandas':'RGB 3/2/1 + PAN 0 (fusao PCA)','nivel_produto':'L4 DN / RGB fusionado PCA','observacao':'Contribuicao efetiva na grade do mosaico. Prioridade e NoData reproduzidos; RGB e alpha conferidos. area_otf em m2.','area_otf':area,'MI':mi,'num_art':num,'cena_id':md['id'],'orbita':md['orbita'],'ponto':md['ponto'],'arquivo':md['path'].name,'epsg_orto':str(epsg),'area_m2':area,'pct_mi':100*area/mi_area,'rotulo':label})
    for code in used:
     md=metadata[code];num=numbering[code]
     write(legend,None,{'MI':mi,'num_art':num,'cena_id':md['id'],'data':md['date'],'rotulo':'{} - CBERS-4A/WPM [{}] - {}/{}'.format(num,md['date'],md['orbita'],md['ponto']),'area_m2':areas[code],'pct_mi':100*areas[code]/mi_area})
    frame=polygonal(geometry);frame.Transform(osr.CoordinateTransformation(vs,target));write(frames,frame,{'MI':mi,'n_imagens':len(used),'area_m2':mi_area,'area_sem_imagem_m2':gap_area})
    out.CommitTransaction()
    summary.append({'MI':mi,'mosaico':str(products[mi]),'n_imagens':len(used),'area_MI_m2':mi_area,'area_articulada_m2':sum(areas.values()),'area_lacunas_vetorizadas_m2':gap_area,'area_residuo_borda_m2':mi_area-sum(areas.values())-gap_area,'divergencias_RGB':rgb_disagreement,'divergencias_alpha':alpha_disagreement,'fontes':[dict(num_art=numbering[c],cena=metadata[c]['id'],area_m2=areas[c])for c in used]})
    # Pequeno residuo na borda e possivel: recorte vetorial exato versus centro dos pixels.
    pl=None;poly=None;ids=None;mi_mask=None;mosaic=None
   art=None;gaps=None;frames=None;legend=None;out=None
   (tmp/'resultado.gpkg').replace(output)
  finally:
   sources.clear()
   vrt=cl=cut=pl=poly=ids=mi_mask=mosaic=None
   art=gaps=frames=legend=out=None
 report=output.with_suffix('.json');report.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
 print('\nPRONTO: '+str(output)+'\nRelatorio: '+str(report),flush=True)
 return 0

if __name__=='__main__':
 try:sys.exit(main())
 except Exception as e:print('ERRO: '+str(e),file=sys.stderr);sys.exit(1)
