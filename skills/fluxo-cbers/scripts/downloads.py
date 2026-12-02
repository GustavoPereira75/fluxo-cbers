"""Downloads retomaveis e validacao dos arquivos selecionados."""
import hashlib
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from catalogo import atomic_json, geo, read_json

def sha256(path):
    h=hashlib.sha256();last=time.monotonic();done=0;total=path.stat().st_size
    with path.open('rb') as f:
        for block in iter(lambda:f.read(8*1024*1024),b''):
            h.update(block);done+=len(block)
            if time.monotonic()-last>15:
                print('  Integridade: {:.0f}%'.format(done*100/max(1,total)),flush=True);last=time.monotonic()
    return h.hexdigest()

def validate_file(path, row, cache=None):
    path=Path(path)
    if not path.is_file():raise ValueError('Arquivo ausente: '+path.name)
    expected=row.get('tamanho_bytes');stat=path.stat()
    if expected is not None and stat.st_size!=int(expected):
        raise ValueError('{}: tamanho {}, esperado {} bytes'.format(path.name,stat.st_size,expected))
    key='{}:{}:{}:{}'.format(path.resolve(),stat.st_size,stat.st_mtime_ns,row.get('checksum'))
    if cache is not None and key in cache:return cache[key]
    checksum=row.get('checksum') or '';checked=False
    if re.fullmatch(r'1220[0-9a-fA-F]{64}',checksum):
        if sha256(path)!=checksum[4:].lower():raise ValueError('Checksum SHA-256 divergente: '+path.name)
        checked=True
    gdal,_,_=geo();ds=gdal.Open(str(path))
    if ds is None or ds.RasterCount!=3 or not ds.GetProjection():raise ValueError('Esperado GeoTIFF RGB georreferenciado: '+path.name)
    if any(ds.GetRasterBand(i).DataType!=gdal.GDT_Byte for i in (1,2,3)):
        raise ValueError('Esperado RGB de 8 bits: '+path.name)
    for x,y in [(0,0),(ds.RasterXSize//2,ds.RasterYSize//2),(ds.RasterXSize-1,ds.RasterYSize-1)]:
        ds.ReadAsArray(x,y,1,1)
    ds=None
    result={'arquivo':path.name,'bytes':stat.st_size,'sha256_conferido':checked}
    if cache is not None:cache[key]=result
    return result

def verify_project(project, manifest):
    cachepath=project/'logs/integridade_cache.json'
    cache=read_json(cachepath) if cachepath.exists() else {}
    results=[];errors=[]
    for i,row in enumerate(manifest['cenas'],1):
        print('Conferindo {}/{}: {}'.format(i,len(manifest['cenas']),row['arquivo']),flush=True)
        try: results.append(validate_file(project/'02_imagens'/row['arquivo'],row,cache))
        except Exception as exc: errors.append(str(exc))
        atomic_json(cachepath,cache)
    atomic_json(project/'logs/conferencia_downloads.json',{'arquivos':results,'erros':errors})
    if errors:raise ValueError('Downloads incompletos/invalidos:\n- '+'\n- '.join(errors)+'\nColoque os TIFFs com os nomes originais na pasta 02_imagens ou execute baixar.')
    print('Downloads conferidos. {} de {} com SHA-256 do catalogo.'.format(sum(r['sha256_conferido'] for r in results),len(results)),flush=True)
    return results

def download_one(row, folder):
    dest=folder/row['arquivo'];part=dest.with_name(dest.name+'.part');state=part.with_suffix('.part.json')
    if dest.exists():
        validate_file(dest,row);print('Ja baixado e valido: '+dest.name,flush=True);return
    identity={'url':row['url'],'checksum':row.get('checksum'),'tamanho_bytes':row.get('tamanho_bytes')}
    if part.exists() and (not state.exists() or any(read_json(state).get(k)!=v for k,v in identity.items())):
        raise ValueError('Download parcial de outra selecao: '+str(part)+'. Mova-o antes de tentar novamente.')
    old=read_json(state) if state.exists() else identity
    atomic_json(state,old)
    for attempt in range(4):
        offset=part.stat().st_size if part.exists() else 0
        expected=row.get('tamanho_bytes')
        if expected is not None and offset==int(expected):break
        headers={'User-Agent':'FluxoCBERS/1.0','Accept-Encoding':'identity'}
        if offset:
            headers['Range']='bytes={}-'.format(offset)
            validator=old.get('etag') or old.get('last_modified')
            if validator:headers['If-Range']=validator
        try:
            req=urllib.request.Request(row['url'],headers=headers)
            with urllib.request.urlopen(req,timeout=90) as response:
                status=response.status;append=False
                if status==206:
                    match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',response.headers.get('Content-Range',''))
                    if not match or int(match[1])!=offset:raise ValueError('Content-Range inesperado; parcial preservado.')
                    if expected is not None and int(match[3])!=int(expected):raise ValueError('Tamanho remoto mudou; atualize o catalogo.')
                    append=offset>0
                elif status==200:offset=0
                else:raise ValueError('Resposta de download inesperada: '+str(status))
                old=dict(identity,etag=response.headers.get('ETag'),last_modified=response.headers.get('Last-Modified'))
                atomic_json(state,old)
                last=time.monotonic();written=offset
                with part.open('ab' if append else 'wb') as output:
                    while True:
                        block=response.read(4*1024*1024)
                        if not block:break
                        output.write(block);written+=len(block)
                        if time.monotonic()-last>10:
                            print('  {:.2f} GB recebidos'.format(written/1e9),flush=True);last=time.monotonic()
                if expected is not None and written!=int(expected):raise OSError('Download terminou com tamanho incompleto.')
            break
        except (urllib.error.URLError,TimeoutError,OSError):
            if attempt==3:raise
            print('  Conexao interrompida; retomando o parcial...',flush=True);time.sleep(2**attempt)
    validate_file(part,row)
    part.replace(dest)
    if state.exists():state.unlink()
    print('Concluido: '+dest.name,flush=True)

def download_project(project,manifest):
    folder=project/'02_imagens';folder.mkdir(exist_ok=True)
    for i,row in enumerate(manifest['cenas'],1):
        print('\nDownload {}/{}: {}'.format(i,len(manifest['cenas']),row['arquivo']),flush=True)
        download_one(row,folder)
