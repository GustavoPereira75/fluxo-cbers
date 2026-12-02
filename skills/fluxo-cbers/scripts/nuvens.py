"""Politica explicita: percentual desconhecido nunca equivale a zero."""
import math

def policy(maximum, unknown):
    if not isinstance(maximum,(int,float)) or not math.isfinite(maximum) or not 0<=maximum<=100:
        raise ValueError('Informe --max-nuvens entre 0 e 100; nao ha valor presumido.')
    if unknown not in ('excluir','revisar','aceitar'):
        raise ValueError('Politica para nuvens desconhecidas invalida.')
    return {'maximo_percentual':maximum,'sem_informacao':unknown,
            'escopo':'cena_inteira_no_catalogo','nao_e_mascara_de_nuvens':True}

def get_policy(config):
    p=config.get('politica_nuvens')
    if not isinstance(p,dict):raise ValueError('Defina a politica-nuvens antes de buscar/baixar/processar.')
    return policy(p.get('maximo_percentual'),p.get('sem_informacao'))

def filter_rows(rows,config):
    p=get_policy(config)
    return [r for r in rows if ((r.get('nuvens_percentual') is None and p['sem_informacao']!='excluir') or
            (r.get('nuvens_percentual') is not None and r['nuvens_percentual']<=p['maximo_percentual']))]

def check_selection(manifest,config):
    p=get_policy(config);missing=[];exceeded=[]
    for r in manifest['cenas']:
        value=r.get('nuvens_percentual')
        if value is None:missing.append(r['id'])
        elif value>p['maximo_percentual']:exceeded.append(r['id'])
    if exceeded:raise ValueError('Cenas acima do limite de nuvens: '+', '.join(exceeded))
    if missing and p['sem_informacao']!='aceitar':
        raise ValueError('Nebulosidade desconhecida: '+', '.join(missing)+
            '. Revise a selecao ou registre a decisao explicita do usuario com politica-nuvens. Nao presuma zero.')
    return {'politica':p,'cenas_sem_indice':missing,
            'limite_numerico_verificado_para_todas':not bool(missing),
            'fonte':'metadado de cena STAC; nao certifica a porcao dentro de cada MI'}
