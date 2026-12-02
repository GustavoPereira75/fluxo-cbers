"""Servidor HTTP local: Range, servidor que ignora Range e tamanho errado."""
import hashlib
import http.server
import sys
import tempfile
import threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from catalogo import atomic_json
from downloads import download_one
from osgeo import gdal,osr
import numpy as np

with tempfile.TemporaryDirectory(prefix='teste_download_cbers_') as temp:
    p=Path(temp);original=p/'original.tif'
    ds=gdal.GetDriverByName('GTiff').Create(str(original),40,40,3,gdal.GDT_Byte)
    s=osr.SpatialReference();s.ImportFromEPSG(31983);ds.SetProjection(s.ExportToWkt());ds.SetGeoTransform([300000,2,0,7400000,0,-2])
    for b in range(1,4):ds.GetRasterBand(b).WriteArray(np.full((40,40),b*30,np.uint8))
    ds=None;payload=original.read_bytes();requests=[]
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            offset=int(self.headers.get('Range','bytes=0-').split('=')[1].split('-')[0]);requests.append((self.path,offset))
            if 'ignore' in self.path:offset=0
            self.send_response(206 if offset else 200)
            if offset:self.send_header('Content-Range','bytes {}-{}/{}'.format(offset,len(payload)-1,len(payload)))
            self.send_header('Content-Length',str(len(payload)-offset));self.send_header('ETag','"fixture"');self.end_headers();self.wfile.write(payload[offset:])
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        for mode in ['range','ignore']:
            row={'arquivo':mode+'.tif','url':'http://127.0.0.1:{}/{}'.format(server.server_port,mode),'tamanho_bytes':len(payload),'checksum':'1220'+hashlib.sha256(payload).hexdigest()}
            part=p/(mode+'.tif.part');part.write_bytes(payload[:100])
            atomic_json(part.with_suffix('.part.json'),{k:row[k] for k in ('url','tamanho_bytes','checksum')})
            download_one(row,p)
            assert (p/row['arquivo']).read_bytes()==payload
            assert not part.exists()
        assert all(offset==100 for _,offset in requests)
        row={'arquivo':'wrong.tif','url':'http://127.0.0.1:{}/wrong'.format(server.server_port),'tamanho_bytes':len(payload)+1,'checksum':None}
        part=p/'wrong.tif.part';part.write_bytes(payload[:100]);atomic_json(part.with_suffix('.part.json'),{k:row[k] for k in ('url','tamanho_bytes','checksum')})
        try:download_one(row,p)
        except ValueError as exc:assert 'Tamanho remoto mudou' in str(exc)
        else:raise AssertionError('Aceitou tamanho remoto divergente')
        assert not (p/'wrong.tif').exists()
    finally:server.shutdown();server.server_close();thread.join(timeout=2)
print('TESTE DOWNLOAD OK: retomada Range, reinicio quando Range ignorado e rejeicao de tamanho divergente.')
