"""Gera o inventário histórico exclusivamente a partir da base pública."""
import csv
import re
from collections import Counter, defaultdict
from contextlib import closing
from html.parser import HTMLParser
from itertools import groupby

import acervo

RAIZ = acervo.RAIZ
MAPA = 'pesquisa-cartografica/trechos-em-pesquisa.html'
ORDEM = ['Centro', 'Setor Oeste', 'Setor Aeroporto', 'Vila Bela', 'Vila Nunes',
         'Vila Santos Dumont', 'Vila Santos Dumont II', 'São Francisco de Assis', 'Jardim América']
ESPECIAIS = {
    '75650-959': 'Serviço de retirada',
    '75650-970': 'Agência dos Correios',
    '75658-899': 'Área rural',
    '75659-100': 'Localidade de Rancho Alegre',
}
ACOES = {
    'Registro especial': 'Conferir a abrangência postal separadamente das leis de vias.',
    'Lei da via': 'Delimitar o percurso na data do ato e confrontar com o bairro postal.',
    'Nome em fonte': 'Procurar o ato de denominação ou de mudança pelos dois nomes.',
    'Nota territorial': 'Verificar a continuidade da via na planta e no limite de bairro.',
    'Variante postal': 'Comparar edições e conferir se a lei trata do mesmo trecho.',
    'Menção no mapa': 'Ler o recorte e distinguir a via de uma referência do entorno.',
    'Triagem inicial': 'Pesquisar o nome e as variantes na planta original e nos atos municipais.',
}


class Mencoes(HTMLParser):
    """Considera apenas CEPs no texto de artigos, sem inferir vínculos."""
    def __init__(self):
        super().__init__()
        self.artigo = None
        self.indice = defaultdict(set)

    def handle_starttag(self, tag, attrs):
        if tag == 'article':
            self.artigo = dict(attrs).get('id')

    def handle_endtag(self, tag):
        if tag == 'article':
            self.artigo = None

    def handle_data(self, data):
        if self.artigo:
            for cep in re.findall(r'\b7565\d-\d{3}\b', data):
                self.indice[cep].add(self.artigo)


def inventario(db):
    acervo.preparar_consulta_atual(db)
    mapa = Mencoes()
    mapa.feed((RAIZ / MAPA).read_text(encoding='utf-8'))
    mapa.close()
    historico = defaultdict(list)
    for r in db.execute('SELECT * FROM nome_historico_v1 ORDER BY ano, nome, id'):
        historico[r['trecho_canonico_id']].append(r)
    variantes = defaultdict(set)
    for tid, nome in db.execute("""
            SELECT e.principal_id, o.nome_original FROM equivalencia_trecho e
            JOIN observacao_postal o ON o.trecho_id = e.anterior_id
            JOIN fonte f ON f.id = o.fonte_id WHERE f.tipo = 'lista_postal'
            AND f.referencia < (SELECT max(referencia) FROM fonte WHERE abrangencia = 'integral')"""):
        variantes[tid].add(nome)
    linhas = []
    for r in db.execute("SELECT * FROM consulta_atual WHERE situacao_historico='historico_a_confirmar'"):
        tid, cep = r['trecho_id'], r['cep_publicado']
        nome, bairro = r['nome_postal_publicado'], r['bairro']
        endereco = (nome, bairro, cep)
        ato = acervo.HISTORICO_DA_VIA.get(endereco)
        nota = acervo.NOTAS_DE_TRECHO.get(endereco, '')
        nomes = historico[tid]
        outros = sorted(n for n in variantes[tid] if acervo.chave(n) != acervo.chave(nome))
        artigos = sorted(mapa.indice[cep])
        etapa = next(rotulo for teste, rotulo in [
            (cep in ESPECIAIS, 'Registro especial'), (ato, 'Lei da via'),
            (nomes, 'Nome em fonte'), (nota, 'Nota territorial'),
            (outros, 'Variante postal'), (artigos, 'Menção no mapa'), (True, 'Triagem inicial')
        ] if teste)
        lei = next((a for a in acervo.atos(db, ato[0]) if a['fonte_id'] == ato[1]), None) if ato else None
        if ato and not lei:
            raise ValueError(f'Ato ausente para {cep}')
        linhas.append(dict(
            bairro=bairro or 'Sem bairro informado', cep=cep, nome_postal=nome,
            etapa=etapa, proxima_acao=ACOES[etapa], tipo_especial=ESPECIAIS.get(cep, ''),
            lei_da_via=ato[1] if ato else '', nome_anterior_na_lei=lei['nome_anterior'] if lei else '',
            documento_lei=lei['url'] if lei else '', nota_territorial=nota,
            nomes_documentados=' | '.join(dict.fromkeys(h['nome'] for h in nomes)),
            fontes_historicas=' | '.join(f"{h['nome']} ({h['ano']}, pp. {h['pagina']} e {h['pagina_correspondencia']}) {h['url']}" for h in nomes),
            variantes_postais=' | '.join(outros), mencoes_mapa=' | '.join(f'{MAPA}#{a}' for a in artigos),
            fonte_postal=r['fonte_postal_id'], pagina=r['pagina_fonte_postal'],
            url_postal=r['url_fonte_postal'], trecho_id=tid))
    return sorted(linhas, key=lambda l: (ORDEM.index(l['bairro']) if l['bairro'] in ORDEM else len(ORDEM),
                                         l['bairro'], l['cep'], l['trecho_id']))


def relatorio(linhas):
    grupos = {b: list(rs) for b, rs in groupby(linhas, key=lambda l: l['bairro'])}
    contagem = Counter(l['etapa'] for l in linhas)
    saida = ['# Histórico a confirmar por bairro', '',
             f"**{len(linhas)} fichas postais em {len(grupos)} grupos de bairro ou localidade.** "
             'Uma via pode ter vários CEPs. A fila inclui serviços e áreas de cobertura. '
             'O cadastro sem bairro informado permanece separado.', '',
             '[Planejamento](PLANO.md) · [Inventário completo em CSV](INVENTARIO-HISTORICO.csv) · '
             '[Pesquisa do Centro](HISTORICO-CENTRO.md) · [Pesquisa do Setor Oeste](HISTORICO-SETOR-OESTE.md) · [Pesquisa do Setor Aeroporto](HISTORICO-SETOR-AEROPORTO.md) · [Vila Bela e Vila Nunes](HISTORICO-VILA-BELA-E-VILA-NUNES.md) · [Vila Santos Dumont e segunda etapa](HISTORICO-VILA-SANTOS-DUMONT.md) · [São Francisco de Assis e Jardim América](HISTORICO-SAO-FRANCISCO-E-JARDIM-AMERICA.md) · [Barra do Cordeiro](HISTORICO-BARRA-DO-CORDEIRO.md) · [Recanto das Araras](HISTORICO-RECANTO-DAS-ARARAS.md) · [Monte Verde](HISTORICO-MONTE-VERDE.md) · [Cristina Park](HISTORICO-CRISTINA-PARK.md) · [Dona Ondina](HISTORICO-DONA-ONDINA.md) · [Cordeiro II](HISTORICO-CORDEIRO-II.md) · [Cristo Redentor e Alameda Jonas](HISTORICO-CRISTO-REDENTOR.md) · [Jardim Santa Fé e José Jesuíno Filho](HISTORICO-SANTA-FE-E-JOSE-JESUINO.md) · [Jardim Bela Vista e etapas II a IV](HISTORICO-JARDIM-BELA-VISTA.md) · [Jardim Portugal, Hadassa e ruas FC](HISTORICO-JARDIM-PORTUGAL.md) · [Geraldino, Rodrigo e Correia Bueno](HISTORICO-GERALDINO-E-RODRIGO.md) · [Cordeiro, Adedimas e Cristina](HISTORICO-CORDEIRO-ADEDIMAS.md) · [Professor José Cândido e BV-1](HISTORICO-CORDEIRO-BV-1.md) · [Beraldino Jesuíno e Firmo Antônio](HISTORICO-BERALDINO-E-FIRMO.md) · [Manoel Mendonça, Ermelinda e passagem](HISTORICO-CRISTO-MANOEL-ERMELINDA.md) · [Viela 1 e ruas do São Pedro](HISTORICO-SAO-PEDRO-VIELA.md) · [Gumercindo e ruas 1 de São Pedro](HISTORICO-SAO-PEDRO-GUMERCINDO.md) · [Coronel Fernando Barbosa](HISTORICO-FERNANDO-BARBOSA.md) · [Santa Terezinha](HISTORICO-SANTA-TEREZINHA.md) · [Parque das Laranjeiras](HISTORICO-PARQUE-DAS-LARANJEIRAS.md) · [Jardim Helena e Solar do Bosque](HISTORICO-JARDIM-HELENA-E-SOLAR-DO-BOSQUE.md) · [Ipês e Aldeia](HISTORICO-IPES-E-ALDEIA.md) · [Sul dos Pomares](HISTORICO-SUL-DOS-POMARES.md) · [Arca de Noé](HISTORICO-ARCA-DE-NOE.md) · [Pendências de CEP](PENDENCIAS-CEP.md)', '',
             'Cada ficha entra na primeira categoria aplicável, na ordem abaixo. O CSV conserva as demais pistas, '
             'as fontes e o identificador do trecho. Uma menção no mapa pode ser apenas uma comparação. '
             'A triagem inicial indica que estes critérios não encontraram pista específica. '
             'Isso não permite concluir que o nome nunca mudou.', '',
             '| Classificação | Fichas | Próxima verificação |', '|---|---:|---|']
    saida.extend(f'| {e} | {contagem[e]} | {acao} |' for e, acao in ACOES.items())
    saida += ['', '## Fila por bairro', '', '| Bairro ou localidade | Total | Lei ou nome em fonte | Outras pistas | Triagem inicial | Especiais |',
              '|---|---:|---:|---:|---:|---:|']
    for b, rs in grupos.items():
        c = Counter(l['etapa'] for l in rs)
        saida.append(f"| {b} | {len(rs)} | {c['Lei da via'] + c['Nome em fonte']} | "
                     f"{c['Nota territorial'] + c['Variante postal'] + c['Menção no mapa']} | "
                     f"{c['Triagem inicial']} | {c['Registro especial']} |")
    saida += ['', '## Fichas por bairro', '',
              'Os links numéricos abrem os artigos que mencionam o CEP no caderno cartográfico. '
              'A coluna de pistas mostra também nomes de edições postais anteriores, sujeitos a conferência.', '']
    for b, rs in grupos.items():
        saida += [f'### {b}', '', '| CEP | Nome postal | Classificação | Pistas | Mapa |', '|---|---|---|---|---|']
        for l in rs:
            links = ' '.join(f'[{i}]({url})' for i, url in enumerate(l['mencoes_mapa'].split(' | '), 1) if url)
            pistas = ' · '.join(l[k].replace(' | ', ' / ') for k in
                                ('tipo_especial', 'lei_da_via', 'nome_anterior_na_lei', 'nomes_documentados', 'variantes_postais') if l[k])
            saida.append(f"| {l['cep']} | {l['nome_postal']} | {l['etapa']} | {pistas or '—'} | {links or '—'} |")
        saida.append('')
    return '\n'.join(saida)


if __name__ == '__main__':
    with closing(acervo.abrir_banco(acervo.BASE_INICIAL)) as db:
        linhas = inventario(db)
    with (RAIZ / 'INVENTARIO-HISTORICO.csv').open('w', encoding='utf-8-sig', newline='') as arq:
        tabela = csv.DictWriter(arq, fieldnames=list(linhas[0]), delimiter=';', lineterminator='\n')
        tabela.writeheader()
        tabela.writerows(linhas)
    (RAIZ / 'INVENTARIO-HISTORICO.md').write_text(relatorio(linhas), encoding='utf-8', newline='\n')
