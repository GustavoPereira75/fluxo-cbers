"""Teste integrado offline: vetor -> HTML -> selecao -> TIFFs -> faixas."""
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path
import numpy as np
from osgeo import gdal,ogr,osr

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import fluxo
from catalogo import crs,atomic_json,read_json

def fixture(p):
    source=p/'fontes';source.mkdir();s=crs(31983)
    names=['CBERS4A_WPM_PCA_RGB321_20250901_203_142','CBERS4A_WPM_PCA_RGB321_20261110_209_140']
    items=[]
    transform=osr.CoordinateTransformation(s,crs(4326))
    for i,ident in enumerate(names):
        path=source/(ident+'.tif')
        ds=gdal.GetDriverByName('GTiff').Create(str(path),300,300,3,gdal.GDT_Byte)
        ds.SetProjection(s.ExportToWkt());ds.SetGeoTransform([299800,2,0,7400300,0,-2])
        array=np.full((3,300,300),30+i*70,np.uint8)
        if i:array[:,:,:150]=0;array[0,100,160]=0
        for b in range(3):ds.GetRasterBand(b+1).WriteArray(array[b])
        ds=None
        footprint=ogr.CreateGeometryFromWkt('POLYGON ((299800 7399700,300400 7399700,300400 7400300,299800 7400300,299800 7399700))')
        footprint.Transform(transform)
        items.append({'type':'Feature','id':ident,'geometry':json.loads(footprint.ExportToJson()),
                      'properties':{'datetime':['2025-09-01T00:00:00Z','2026-11-10T00:00:00Z'][i],'eo:cloud_cover':None},
                      'assets':{'tci':{'href':'https://example.test/'+path.name,'bdc:size':path.stat().st_size,
                       'checksum:multihash':'1220'+hashlib.sha256(path.read_bytes()).hexdigest()}}})
    gpkg=p/'entrada_origem.gpkg';ds=ogr.GetDriverByName('GPKG').CreateDataSource(str(gpkg))
    layer=ds.CreateLayer('folhas',s,ogr.wkbPolygon);layer.CreateField(ogr.FieldDefn('carta',ogr.OFTString))
    for mi,wkt in [('A','POLYGON ((300000 7400000,300200 7400000,300200 7400200,300000 7400200,300000 7400000))'),('B','POLYGON ((300210 7400000,300280 7400000,300280 7400100,300210 7400100,300210 7400000))')]:
        f=ogr.Feature(layer.GetLayerDefn());f.SetField('carta',mi);f.SetGeometry(ogr.CreateGeometryFromWkt(wkt));layer.CreateFeature(f)
    f=None;layer=None;ds=None
    catalog=p/'catalogo.json';atomic_json(catalog,{'type':'FeatureCollection','features':items})
    return gpkg,catalog,source,names

def run(p):
    gpkg,catalog,source,names=fixture(p);project=p/'projeto'
    fluxo.dispatch(['iniciar','--vetor',str(gpkg),'--projeto',str(project),'--max-nuvens','20','--nuvens-desconhecidas','aceitar','--campo','carta','--camada','folhas','--catalogo-json',str(catalog)])
    assert (project/'01_catalogo/downloads.html').exists()
    assert '__DADOS_JSON__' not in (project/'01_catalogo/downloads.html').read_text(encoding='utf-8')
    chosen=p/'escolha.json';atomic_json(chosen,{'ids':list(reversed(names))})
    fluxo.dispatch(['selecionar','--projeto',str(project),'--arquivo',str(chosen)])
    try:fluxo.dispatch(['executar','--projeto',str(project)])
    except ValueError as exc:assert 'ausente' in str(exc)
    else:raise AssertionError('Aceitou downloads ausentes')
    for path in source.glob('*.tif'):shutil.copy2(path,project/'02_imagens'/path.name)
    # Um TIFF extra nao selecionado nao pode entrar no mosaico.
    extra=project/'02_imagens/CBERS4A_WPM_PCA_RGB321_20200101_999_999.tif'
    shutil.copy2(next(source.glob('*.tif')),extra)
    fluxo.dispatch(['executar','--projeto',str(project)])
    products=list((project/'03_mosaicos').glob('MI_*.tif'))
    assert len(products)==2
    for path in products:
        ds=gdal.Open(str(path));cs=osr.SpatialReference();cs.ImportFromWkt(ds.GetProjection())
        assert cs.GetAuthorityCode(None)=='4674';assert ds.GetMetadataItem('BUFFER_MI_METROS')=='50.0'
        assert extra.name not in ds.GetMetadataItem('FONTES_ORDEM_BAIXA_PARA_ALTA')
        assert all(ds.GetRasterBand(b).GetNoDataValue() is None for b in range(1,5));ds=None
    clean=project/'05_faixas/faixas_projeto.gpkg';assert clean.exists()
    ds=ogr.Open(str(clean));layer=ds.GetLayerByName('edicao_articulacao_imagem_a')
    assert {f['MI'] for f in layer}=={'A','B'}
    layer.ResetReading();assert all(f.GetGeometryRef().IsValid() for f in layer)
    layer=None;ds=None
    stamp=clean.stat().st_mtime_ns
    fluxo.dispatch(['executar','--projeto',str(project)])
    assert clean.stat().st_mtime_ns==stamp
    # Cache invalida se o arquivo for alterado; checksum real e verificado.
    bad=project/'02_imagens'/(names[0]+'.tif');raw=bytearray(bad.read_bytes());raw[-1]^=1;bad.write_bytes(raw)
    try:fluxo.dispatch(['conferir','--projeto',str(project)])
    except ValueError as exc:assert 'Checksum' in str(exc)
    else:raise AssertionError('Aceitou TIFF corrompido')
    shutil.copy2(source/bad.name,bad)
    print('TESTE INTEGRADO OK: selecao editavel, downloads, fontes extras ignoradas, 4674, buffer, faixas, retomada e integridade.')
    return project

if __name__=='__main__':
    if len(sys.argv)>1:
        folder=Path(sys.argv[1]).resolve();folder.mkdir(parents=True,exist_ok=True);run(folder)
    else:
        with tempfile.TemporaryDirectory(prefix='teste_fluxo_cbers_') as temp:run(Path(temp))
