"""Regras de nuvens: nao converter desconhecido em zero nem relaxar limite."""
import sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from nuvens import policy,filter_rows,check_selection
from catalogo import read_json
from teste_fluxo import fixture
import fluxo

rows=[{'id':'limpa','nuvens_percentual':0},{'id':'limite','nuvens_percentual':10},
      {'id':'acima','nuvens_percentual':11},{'id':'desconhecida','nuvens_percentual':None}]
for invalid in [-1,101,float('nan'),None]:
    try:policy(invalid,'revisar')
    except ValueError:pass
    else:raise AssertionError('Limite invalido aceito')
config={'politica_nuvens':policy(10,'excluir')}
assert [r['id'] for r in filter_rows(rows,config)]==['limpa','limite']
config['politica_nuvens']=policy(10,'revisar')
assert [r['id'] for r in filter_rows(rows,config)]==['limpa','limite','desconhecida']
try:check_selection({'cenas':[rows[-1]]},config)
except ValueError as e:assert 'desconhecida' in str(e)
else:raise AssertionError('Desconhecida passou sem decisao')
config['politica_nuvens']=policy(10,'aceitar')
report=check_selection({'cenas':[rows[-1]]},config)
assert report['limite_numerico_verificado_para_todas'] is False
try:check_selection({'cenas':[rows[2]]},config)
except ValueError:pass
else:raise AssertionError('Aceitar desconhecido relaxou limite conhecido')

with tempfile.TemporaryDirectory(prefix='teste_nuvens_') as tmp:
    p=Path(tmp);vector,catalog,source,ids=fixture(p);project=p/'projeto'
    fluxo.dispatch(['iniciar','--vetor',str(vector),'--camada','folhas','--campo','carta',
                    '--projeto',str(project),'--max-nuvens','10','--catalogo-json',str(catalog)])
    assert read_json(project/'projeto.json')['politica_nuvens']['sem_informacao']=='revisar'
    # Deve parar antes de verificar TIFFs, baixar ou chamar os motores.
    for command in ['baixar','executar']:
        try:fluxo.dispatch([command,'--projeto',str(project)])
        except ValueError as e:assert 'Nebulosidade desconhecida' in str(e)
        else:raise AssertionError('Processamento desconhecido nao bloqueado')
    fluxo.dispatch(['politica-nuvens','--projeto',str(project),'--max-nuvens','10','--nuvens-desconhecidas','aceitar'])
    try:fluxo.manifest_for(*fluxo.load_project(project))
    except ValueError as e:assert 'buscar novamente' in str(e)
    else:raise AssertionError('Politica mudou mas selecao antiga permaneceu valida')
    fluxo.dispatch(['buscar','--projeto',str(project),'--catalogo-json',str(catalog)])
    root,c=fluxo.load_project(project);manifest=fluxo.manifest_for(root,c)
    assert not check_selection(manifest,c)['limite_numerico_verificado_para_todas']
print('TESTE NUVENS OK: limiar, nulo, bloqueio, excecao explicita e invalidacao de selecao.')
