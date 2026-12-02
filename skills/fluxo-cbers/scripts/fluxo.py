#!/usr/bin/env python3
"""Fluxo CBERS: vetor -> catalogo/HTML -> downloads -> mosaicos -> faixas."""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import shutil
import tempfile
import time

from catalogo import (atomic_json, read_json, normalize_vector, search_geometry,
    fetch_items, candidates, propose, save_selection, render_html, geo)
from downloads import download_project, verify_project
from nuvens import policy, filter_rows, check_selection

HERE=Path(__file__).resolve().parent
VERSION='1.1.0'
FOLDERS=['01_catalogo','02_imagens','03_mosaicos','04_articulacao','05_faixas','logs']

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def signature(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def project_path(value):
    return Path(value).expanduser().resolve()

def load_project(value):
    root=project_path(value)
    if not (root/'projeto.json').is_file():raise ValueError('Projeto nao iniciado: '+str(root))
    config=read_json(root/'projeto.json')
    if config.get('versao')!=1:raise ValueError('Versao de projeto nao suportada.')
    if config.get('epsg_saida')!=4674:raise ValueError('Este fluxo entrega EPSG:4674. Restaure epsg_saida=4674.')
    for key,zero_ok in [('buffer_m',True),('resolucao_m',False),('memoria_mb',False),('threads',False),('tolerancia_faixas_m',True),('area_minima_faixas_m2',True)]:
        val=config.get(key)
        if not isinstance(val,(int,float)) or not math.isfinite(val) or val<0 or (not zero_ok and val==0):
            raise ValueError('Parametro invalido em projeto.json: '+key)
    if int(config['threads'])!=config['threads'] or int(config['memoria_mb'])!=config['memoria_mb']:
        raise ValueError('threads e memoria_mb devem ser inteiros.')
    return root,config

def search_identity(root,config):
    return signature([digest(root/'entrada.gpkg'),config['buffer_m'],config['inicio'],config['fim'],config.get('politica_nuvens')])

def initialize(a):
    cloud_policy=policy(a.max_nuvens,a.nuvens_desconhecidas)
    root=project_path(a.projeto)
    if root.exists() and any(root.iterdir()):raise ValueError('Escolha uma pasta de projeto nova/vazia para preservar os arquivos existentes.')
    if not math.isfinite(a.buffer) or not math.isfinite(a.resolucao) or a.buffer<0 or a.resolucao<=0:raise ValueError('Buffer >= 0 e resolucao > 0 sao necessarios.')
    if a.inicio:dt.date.fromisoformat(a.inicio)
    if a.fim:dt.date.fromisoformat(a.fim)
    if a.inicio and a.fim and a.inicio>a.fim:raise ValueError('Data inicial posterior a data final.')
    with tempfile.TemporaryDirectory(prefix='entrada_cbers_') as temp:
        normalized=Path(temp)/'entrada.gpkg'
        info=normalize_vector(Path(a.vetor).expanduser().resolve(),normalized,a.camada,a.campo)
        root.mkdir(parents=True,exist_ok=True)
        for name in FOLDERS:(root/name).mkdir(exist_ok=True)
        shutil.copy2(normalized,root/'entrada.gpkg')
    config={'versao':1,'ferramenta':VERSION,'origem':str(Path(a.vetor).resolve()),
            'campo_origem':a.campo,'camada_origem':a.camada,'buffer_m':a.buffer,
            'resolucao_m':a.resolucao,'epsg_saida':4674,'memoria_mb':512,'threads':2,
            'tolerancia_faixas_m':10,'area_minima_faixas_m2':1000,
            'inicio':a.inicio,'fim':a.fim,'politica_nuvens':cloud_policy,**info}
    atomic_json(root/'projeto.json',config)
    print('Projeto iniciado: {} ({} MIs)'.format(root,len(info['mis'])),flush=True)
    if not a.sem_busca: search(root,config,a.catalogo_json)
    return root

def search(root,config,offline=None):
    aoi,metric=search_geometry(root/'entrada.gpkg',config['buffer_m'])
    if offline:
        data=read_json(offline);items=data.get('features',[]) if isinstance(data,dict) else data
    else:items=fetch_items(aoi,config['inicio'],config['fim'])
    atomic_json(root/'01_catalogo/catalogo_stac.json',{'type':'FeatureCollection','features':items})
    rows,shapes=candidates(items,metric)
    rows=[r for r in rows if (not config['inicio'] or r['data']>=config['inicio']) and (not config['fim'] or r['data']<=config['fim'])]
    rows=filter_rows(rows,config)
    if not rows:raise ValueError('Nenhuma cena elegivel apos filtros de area, periodo e nuvens. Consulte 01_catalogo/catalogo_stac.json e a politica do projeto.')
    chosen=propose(rows,shapes,metric)
    if not chosen:raise ValueError('Nenhuma cena com cobertura util encontrada.')
    # Mantem um historico de propostas antes de substituir a selecao vigente.
    selection_path=root/'01_catalogo/selecao.json'
    if selection_path.exists():
        stamp=dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        atomic_json(root/('01_catalogo/selecao_anterior_'+stamp+'.json'),read_json(selection_path))
    atomic_json(root/'01_catalogo/consulta.json',{'assinatura':search_identity(root,config),'consulta_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'candidatas':len(rows)})
    manifest=save_selection(root,rows,chosen,metric,shapes)
    render_html(root,rows,manifest,aoi)
    print('HTML: '+str(root/'01_catalogo/downloads.html'),flush=True)
    print('{} candidatas; {} selecionadas; cobertura geometrica {:.3f}%.'.format(len(rows),len(chosen),manifest['cobertura_geometrica']*100),flush=True)
    print('Revise as previas. Baixe os arquivos em 02_imagens ou use o comando baixar.',flush=True)

def manifest_for(root,config):
    path=root/'01_catalogo/selecao.json';query=root/'01_catalogo/consulta.json'
    if not path.exists() or not query.exists():raise ValueError('Execute buscar primeiro.')
    if read_json(query)['assinatura']!=search_identity(root,config):
        raise ValueError('Vetor, buffer ou periodo mudou. Execute buscar novamente antes de continuar.')
    manifest=read_json(path)
    from catalogo import ID_RE
    if not manifest.get('cenas'):raise ValueError('Selecao vazia.')
    for row in manifest['cenas']:
        if not ID_RE.fullmatch(row['id']) or row['arquivo']!=row['id']+'.tif':raise ValueError('Nome de cena invalido no manifesto.')
    return manifest

def apply_selection(root,config,file):
    data=read_json(file);ids=data.get('ids')
    if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids):raise ValueError('JSON deve conter a lista ids exportada pelo HTML.')
    manifest_for(root,config)
    aoi,metric=search_geometry(root/'entrada.gpkg',config['buffer_m'])
    rows,shapes=candidates(read_json(root/'01_catalogo/catalogo_stac.json')['features'],metric)
    rows=[r for r in rows if (not config['inicio'] or r['data']>=config['inicio']) and (not config['fim'] or r['data']<=config['fim'])]
    rows=filter_rows(rows,config)
    manifest=save_selection(root,rows,ids,metric,shapes);render_html(root,rows,manifest,aoi)
    print('Selecao aplicada: {} cenas; cobertura geometrica {:.3f}%.'.format(len(ids),100*manifest['cobertura_geometrica']),flush=True)

def child(root,script,args):
    stamp=dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    logfile=root/'logs'/(stamp+'_'+Path(script).stem+'.log')
    command=[sys.executable,str(HERE/'motores'/script),*map(str,args)]
    env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUNBUFFERED='1')
    with logfile.open('w',encoding='utf-8') as log:
        log.write(json.dumps(command,ensure_ascii=False)+'\n');log.flush()
        process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',env=env)
        try:
            for line in process.stdout:
                print(line,end='',flush=True);log.write(line);log.flush()
            code=process.wait()
        except BaseException:
            process.terminate();process.wait();raise
    if code:raise RuntimeError('Etapa interrompida. Consulte '+str(logfile))

def file_stamp(path):
    p=Path(path);s=p.stat();return [str(p),s.st_size,s.st_mtime_ns]

def run_pipeline(root,config,a):
    manifest=manifest_for(root,config)
    atomic_json(root/'logs/politica_nuvens.json',check_selection(manifest,config))
    if manifest['cobertura_geometrica']<.99999 and not a.permitir_lacunas:
        raise ValueError('A selecao nao cobre geometricamente toda a area com buffer. Revise o HTML ou use --permitir-lacunas conscientemente.')
    selected=sorted(a.mi or config['mis'])
    if not selected or set(selected)-set(config['mis']):raise ValueError('MI nao encontrado no projeto.')
    # A lista do manifesto e a unica fonte da ordem. Ignora TIFFs extras na pasta.
    (root/'01_catalogo/prioridades.txt').write_text('\n'.join(r['arquivo'] for r in manifest['cenas'])+'\n',encoding='utf-8')
    if a.comando!='faixas':verify_project(root,manifest)
    import re
    names=['MI_'+re.sub(r'[^A-Za-z0-9_-]','_',mi)+'.tif' for mi in selected]
    scope='projeto' if selected==sorted(config['mis']) else ('MI_'+re.sub(r'[^A-Za-z0-9_-]','_',selected[0]) if len(selected)==1 else 'grupo_'+signature(selected)[:8])
    detail=root/'04_articulacao'/('articulacao_'+scope+'.gpkg')
    clean=root/'05_faixas'/('faixas_'+scope+'.gpkg')
    statepath=root/'logs/etapas.json';state=read_json(statepath) if statepath.exists() else {}
    def stage(key,script,args,outputs,inputs):
        sig=signature([VERSION,digest(HERE/'motores'/script),config,selected,inputs])
        record=state.get(key+':'+scope,{})
        present=all(p.exists() for p in outputs)
        if not a.refazer and record.get('assinatura')==sig and present and record.get('saidas')==[file_stamp(p) for p in outputs]:
            print('Etapa ja concluida: '+key,flush=True);return
        if key!='mosaicos' and any(p.exists() for p in outputs) and not a.refazer:
            raise ValueError('Saida existente de outra execucao/alterada: {}. Use --refazer para recriar.'.format(outputs[0]))
        state[key+':'+scope]={'status':'em_execucao','assinatura':sig};atomic_json(statepath,state)
        print('\n=== '+key.upper()+' ===',flush=True)
        child(root,script,args)
        if not all(p.exists() for p in outputs):raise RuntimeError('Etapa nao gerou todas as saidas: '+key)
        state[key+':'+scope]={'status':'concluido','assinatura':sig,'saidas':[file_stamp(p) for p in outputs]};atomic_json(statepath,state)
    mi_args=[v for mi in selected for v in ['--mi',mi]]
    overwrite=['--sobrescrever'] if a.refazer else []
    files=[root/'02_imagens'/r['arquivo'] for r in manifest['cenas']]
    mosaic_files=[root/'03_mosaicos'/n for n in names]
    if a.comando in ('executar','mosaicos'):
        args=[root/'02_imagens','--gpkg',root/'entrada.gpkg','--camada','mi','--campo','MI',
              '--saida',root/'03_mosaicos','--prioridades',root/'01_catalogo/prioridades.txt',
              '--buffer',config['buffer_m'],'--resolucao',config['resolucao_m'],'--epsg','4674',
              '--memoria',config['memoria_mb'],'--threads',config['threads'],*mi_args,*overwrite]
        stage('mosaicos','mosaico_por_mi.py',args,mosaic_files,[manifest,[file_stamp(p) for p in files],digest(root/'entrada.gpkg')])
    if a.comando in ('executar','articulacao'):
        if not all(p.exists() for p in mosaic_files):raise ValueError('Execute mosaicos para os MIs selecionados primeiro.')
        args=[root/'02_imagens','--gpkg',root/'entrada.gpkg','--camada','mi','--mosaicos',root/'03_mosaicos',
              '--saida',detail,'--memoria-warp',config['memoria_mb'],'--threads-warp',config['threads'],*mi_args,*overwrite]
        stage('articulacao','gerar_articulacao_por_mi.py',args,[detail,detail.with_suffix('.json')],[[file_stamp(p) for p in mosaic_files],[file_stamp(p) for p in files],digest(root/'entrada.gpkg')])
    if a.comando in ('executar','faixas'):
        if not detail.exists():raise ValueError('Execute articulacao para estes MIs primeiro.')
        detail_report=detail.with_suffix('.json')
        if detail_report.exists():
            empty=[r['MI'] for r in read_json(detail_report) if not r.get('n_imagens')]
            if empty:raise ValueError('MIs sem pixels validos: '+', '.join(empty)+'. Revise a selecao de cenas antes de gerar as faixas.')
        args=[detail,'--faixas','--saida',clean,'--tolerancia',config['tolerancia_faixas_m'],'--area-minima',config['area_minima_faixas_m2'],*overwrite]
        stage('faixas','simplificar_articulacao.py',args,[clean,clean.with_suffix('.json')],[file_stamp(detail)])
        print('\nESQUEMA FINAL: '+str(clean),flush=True)

def status(root,config):
    print('Projeto: '+str(root));print('{} MIs | buffer {} m | saida EPSG:4674'.format(len(config['mis']),config['buffer_m']))
    try:
        manifest=manifest_for(root,config)
        count=sum((root/'02_imagens'/r['arquivo']).is_file() for r in manifest['cenas'])
        print('{} de {} TIFFs presentes (presenca nao significa integridade).'.format(count,len(manifest['cenas'])))
        print('HTML: '+str(root/'01_catalogo/downloads.html'))
    except ValueError as exc:print(str(exc))
    state=root/'logs/etapas.json'
    if state.exists():
        for key,value in read_json(state).items():print('{}: {}'.format(key,value.get('status')))

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='comando',required=True)
    q=sub.add_parser('iniciar',help='Criar projeto e gerar HTML de downloads')
    q.add_argument('--vetor',required=True);q.add_argument('--projeto',required=True)
    q.add_argument('--max-nuvens',type=float,required=True,help='Limite 0-100 informado pelo usuario; escopo cena do catalogo')
    q.add_argument('--nuvens-desconhecidas',choices=['excluir','revisar','aceitar'],default='revisar')
    q.add_argument('--camada');q.add_argument('--campo',default='MI');q.add_argument('--buffer',type=float,default=50)
    q.add_argument('--resolucao',type=float,default=2);q.add_argument('--inicio');q.add_argument('--fim')
    q.add_argument('--sem-busca',action='store_true');q.add_argument('--catalogo-json',help='Catalogo STAC salvo, para trabalho sem consulta online')
    for name in ['buscar','selecionar','baixar','conferir','status','mosaicos','articulacao','faixas','executar']:
        q=sub.add_parser(name);q.add_argument('--projeto',required=True)
        if name=='buscar':q.add_argument('--catalogo-json')
        if name=='selecionar':q.add_argument('--arquivo',required=True)
        if name in ('mosaicos','articulacao','faixas','executar'):
            q.add_argument('--mi',action='append');q.add_argument('--refazer',action='store_true');q.add_argument('--permitir-lacunas',action='store_true')
    q=sub.add_parser('politica-nuvens');q.add_argument('--projeto',required=True)
    q.add_argument('--max-nuvens',type=float,required=True);q.add_argument('--nuvens-desconhecidas',choices=['excluir','revisar','aceitar'],required=True)
    sub.add_parser('diagnostico',help='Verificar Python, GDAL e numpy')
    return p

def dispatch(argv):
    a=parser().parse_args(argv)
    gdal,_,_=geo()
    import numpy
    if a.comando=='diagnostico':
        print('Python: '+sys.executable);print('GDAL: '+gdal.VersionInfo('--version'));print('numpy: '+numpy.__version__);return
    if a.comando=='iniciar':return initialize(a)
    root,config=load_project(a.projeto)
    if a.comando=='politica-nuvens':
        config['politica_nuvens']=policy(a.max_nuvens,a.nuvens_desconhecidas)
        atomic_json(root/'projeto.json',config)
        print('Politica registrada. Execute buscar novamente (pode usar --catalogo-json com o catalogo salvo).')
    elif a.comando=='buscar':search(root,config,a.catalogo_json)
    elif a.comando=='selecionar':apply_selection(root,config,a.arquivo)
    elif a.comando=='baixar':
        manifest=manifest_for(root,config)
        atomic_json(root/'logs/politica_nuvens.json',check_selection(manifest,config))
        download_project(root,manifest)
    elif a.comando=='conferir':verify_project(root,manifest_for(root,config))
    elif a.comando=='status':status(root,config)
    else:run_pipeline(root,config,a)

def ask(label,default=''):
    text=input(label+(' ['+default+']' if default else '')+': ').strip().strip('"')
    return text or default

def menu():
    active=''
    while True:
        print('\nFLUXO CBERS — vetor, downloads, mosaicos e faixas\n1. Criar projeto e gerar HTML\n2. Abrir projeto existente\n3. Aplicar selecao alterada no HTML\n4. Baixar imagens automaticamente\n5. Conferir downloads\n6. Processar mosaicos e faixas\n7. Ver estado do projeto\n0. Sair')
        choice=ask('Opcao')
        if choice=='0':return
        try:
            if choice=='1':
                vector=ask('Caminho do vetor (GPKG, SHP ou GeoJSON)');project=ask('Pasta NOVA para o projeto')
                layer=ask('Nome da camada (Enter se houver apenas uma)');field=ask('Campo identificador do MI','MI')
                limit=ask('Percentual maximo de nuvens (0 a 100; cena inteira no catalogo)')
                unknown=ask('Sem indice: excluir / revisar / aceitar','revisar')
                args=['iniciar','--vetor',vector,'--projeto',project,'--campo',field,'--max-nuvens',limit,'--nuvens-desconhecidas',unknown]
                if layer:args+=['--camada',layer]
                start=ask('Data inicial AAAA-MM-DD (Enter para todas)');end=ask('Data final AAAA-MM-DD (Enter para todas)')
                if start:args+=['--inicio',start]
                if end:args+=['--fim',end]
                active=str(project_path(project));dispatch(args)
                if os.name=='nt':os.startfile(str(Path(active)/'01_catalogo/downloads.html'))
            elif choice=='2':
                active=str(project_path(ask('Pasta do projeto')));dispatch(['status','--projeto',active])
            elif choice in ('3','4','5','6','7'):
                if not active:active=ask('Pasta do projeto')
                action={'3':'selecionar','4':'baixar','5':'conferir','6':'executar','7':'status'}[choice]
                args=[action,'--projeto',active]
                if choice=='3':args+=['--arquivo',ask('JSON exportado pelo HTML')]
                if choice=='6':
                    mi=ask('MI para teste (Enter para todos)')
                    if mi:args+=['--mi',mi]
                dispatch(args)
            else:print('Opcao invalida.')
        except Exception as exc:print('\nERRO: '+str(exc),flush=True)

if __name__=='__main__':
    try:
        if len(sys.argv)==1:menu()
        else:dispatch(sys.argv[1:])
    except KeyboardInterrupt:print('\nInterrompido. Arquivos concluidos e downloads parciais foram preservados.');sys.exit(130)
    except ImportError as exc:print('ERRO: execute pelo Python do QGIS. Dependencia ausente: '+str(exc));sys.exit(1)
    except Exception as exc:print('ERRO: '+str(exc),file=sys.stderr);sys.exit(1)
