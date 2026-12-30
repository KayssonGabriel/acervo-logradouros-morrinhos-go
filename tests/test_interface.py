import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from interface import criar_servidor


RAIZ = Path(__file__).resolve().parents[1]


class TestInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = tempfile.TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        banco = Path(pasta.name) / 'acervo.sqlite3'
        subprocess.run([sys.executable, '-X', 'utf8', 'acervo.py', '--banco', str(banco), 'importar'],
                       cwd=RAIZ, capture_output=True, check=True)
        cls.servidor = criar_servidor(banco, 0)
        cls.addClassCleanup(cls.servidor.server_close)
        thread = Thread(target=cls.servidor.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.servidor.shutdown)
        cls.url = f'http://127.0.0.1:{cls.servidor.server_port}'

    def ler_json(self, caminho, **params):
        with urlopen(f'{self.url}{caminho}?{urlencode(params)}', timeout=5) as resposta:
            return json.load(resposta)

    def test_busca_com_historico_expoe_somente_dados_de_consulta(self):
        dados = self.ler_json('/api/consulta', q='R. 03, Jardim América')
        trecho, = dados['resultados']
        self.assertEqual(trecho['cep_publicado'], '75650-281')
        self.assertEqual(trecho['historico_nomes'][0]['nome_anterior'], 'Rua 03')
        self.assertTrue(trecho['historico_nomes'][0]['pdf_prefeitura_assinado'])
        self.assertEqual(trecho['historico_nomes'][0]['url'],
                         'https://nucleogov.s3.us-east-2.amazonaws.com/pf_morrinhos/outros/e1bb24f4ee6a3fe0c3a6fdb0d1a1dfdd.pdf')
        self.assertEqual(trecho['conferencia_correios'], 'pendente')
        self.assertNotIn('evidencia_conferencia', trecho)
        self.assertNotIn('arquivo', trecho['observacoes_postais'][0])

    def test_quadro_fiscal_sem_correspondencia_nao_cria_resultado_postal(self):
        for termo, nome in [('R. do Acude', 'Rua do Açude'), ('Matriz', 'Rua da Matriz'),
                            ('Rua Direita', 'Rua Direita'), ('Rua do Dr. Antero', 'Rua do Dr. Antero'),
                            ('R. Dr Antero', 'Rua do Dr. Antero'), ('Doutor Antero', 'Rua do Dr. Antero'),
                            ('Antero', 'Rua do Dr. Antero'), ('Boa Vista', 'Rua Boa Vista'),
                            ('Rua Boa Vista', 'Rua Boa Vista'), ('Rua do Brejo', 'Rua do Brejo'),
                            ('Brejo', 'Rua do Brejo')]:
            with self.subTest(termo=termo):
                dados = self.ler_json('/api/consulta', q=termo)
                self.assertEqual((dados['total'], dados['resultados']), (0, []))
                item, = dados['referencias_historicas']
                self.assertEqual((item['nome'], item['ano']), (nome, 1896))
                self.assertEqual(item['fontes'][0]['pagina'], 50)
                self.assertNotIn('cep_publicado', item)
                self.assertTrue(all('arquivo' not in fonte for fonte in item['fontes']))
        for params in [dict(q='Rua da Matriz', bairro='Centro'), dict(q='Rua Direita, CEP 75650-138'),
                       dict(q='Rua do Açude, Morrinhos/CE'), dict(q='Rua da Matriz', pendencia_cep='sem_cep_atual'),
                       dict(q='Rua das Flores'), dict(q='Praça da Matriz'), dict(q='Rua Direta'),
                       dict(q='Rua Bela Vista'), dict(q='Fazenda Boa Vista'), dict(q='Rua do Brejo', bairro='Centro'),
                       dict(q='Rua do Dr. Antero, CEP 75650-138')]:
            self.assertNotIn('referencias_historicas', self.ler_json('/api/consulta', **params))
        for cep in ('75650-088', '75650-110', '75650-138'):
            ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
            self.assertFalse(ficha['nomes_historicos'])
            self.assertFalse(ficha['historico_nomes'])
            self.assertTrue(ficha['nota_trecho'])
        lei = ficha['fontes_de_trecho'][0]
        self.assertTrue(lei['pdf_camara_assinado'])
        self.assertTrue(lei['ficha_prefeitura'].endswith('id=1320'))
        self.assertTrue(lei['ficha_camara'].endswith('lei-2680-2010'))
        self.assertNotIn('arquivo', lei)

    def test_nomes_de_1896_separam_localizacao_e_mudanca_por_lei(self):
        for nome, cep, pagina, atos in [
            ('Rua das Flores', '75650-072', 94, {3077: True}),
            ('Rua do Comércio', '75650-114', 42, {2648: False, 1075: False}),
            ('Rua Ganganelli', '75650-130', 80, {963: True}),
        ]:
            with self.subTest(nome=nome):
                ficha, = self.ler_json('/api/consulta', q=nome)['resultados']
                self.assertEqual((ficha['bairro'], ficha['cep_publicado']), ('Centro', cep))
                self.assertEqual(ficha['situacao_historico'], 'historico_a_confirmar')
                self.assertFalse(ficha['historico_nomes'])
                uso, = ficha['nomes_historicos']
                self.assertEqual((uso['ano'], uso['pagina'], uso['pagina_correspondencia']), (1896, 50, pagina))
                fontes = ficha['fontes_de_trecho']
                self.assertEqual({int(f['ficha_prefeitura'].split('=')[-1]): bool(f.get('pdf_prefeitura_assinado'))
                                  for f in fontes if 'ficha_prefeitura' in f}, atos)
                self.assertTrue(all('arquivo' not in f for f in fontes))
                por_cep, = self.ler_json('/api/consulta', q=cep)['resultados']
                self.assertEqual(por_cep['fontes_de_trecho'], fontes)
        for cep in ('75656-172', '75650-306', '75650-382', '75650-229'):
            for outra in self.ler_json('/api/consulta', q=cep)['resultados']:
                self.assertFalse({'Rua das Flores', 'Rua do Comércio'} &
                                 {n['nome'] for n in outra['nomes_historicos']})

    def test_rua_21_da_vila_bela_tem_mapa_sem_estender_a_lei_do_oeste(self):
        vila, = self.ler_json('/api/consulta', q='Rua 21, Vila Bela')['resultados']
        atual, = self.ler_json('/api/consulta', q='João Júlio de Oliveira', bairro='Vila Bela')['resultados']
        self.assertEqual(vila['trecho_id'], atual['trecho_id'])
        self.assertEqual(vila['cep_publicado'], '75654-030')
        self.assertFalse(vila['historico_nomes'])
        nome, = vila['nomes_historicos']
        self.assertEqual((nome['nome'], nome['ano']), ('Rua 21', 2010))
        self.assertIn('IBGE', nome['fonte'])
        with urlopen(self.url + nome['url'], timeout=5) as resposta:
            self.assertEqual(resposta.headers.get_content_type(), 'application/pdf')
            self.assertTrue(resposta.read(5).startswith(b'%PDF-'))
        oeste, = self.ler_json('/api/consulta', q='Rua 21, Setor Oeste')['resultados']
        self.assertEqual(oeste['cep_publicado'], '75650-048')
        self.assertEqual(oeste['historico_nomes'][0]['numero'], '506')
        self.assertNotEqual(oeste['trecho_id'], vila['trecho_id'])

    def test_etapas_de_cristina_park_e_sufixos_das_vias(self):
        for termo, finais in [
            ('CP07A', {701, 724}), ('Rua CP-7', {700}), ('CP05', {696}),
            ('Rua CP-7-A Cristina Park II', {724}), ('CP07A, Cristina Parque', {701}),
            ('CP06A, Setor Residencial Cristina Park II', {722}),
            ('CP-3A', {438, 682}), ('CP03A Residencial Cristina Park', {682}),
            ('Rua CP-7A, Cristina Park 2, 75652-701', set()),
            ('Rua CP-8', {702, 726}), ('Rua CP-11', {708, 732}),
        ]:
            with self.subTest(termo=termo):
                vias = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual({v['cep_publicado'] for v in vias}, {f'75652-{n}' for n in finais})

    def test_variantes_do_mapa_nas_quadras_23_e_24(self):
        for nome, fim in [('Coronel Bento', 734), ('Sebastião', 738)]:
            via, = self.ler_json('/api/consulta', q=f'Rua {nome} de Godoy, Cristina Park II')['resultados']
            postal, = self.ler_json('/api/consulta', q=f'Rua {nome} Godoy, Cristina Park 2')['resultados']
            self.assertEqual(via['trecho_id'], postal['trecho_id'])
            self.assertEqual(via['cep_publicado'], f'75652-{fim}')
            self.assertEqual(via['nomes_historicos'][0]['fonte_id'], 'ibge-0127-2022')
            self.assertFalse(via['historico_nomes'])
        vias = self.ler_json('/api/consulta', q='Rua Sebastião Godoy')['resultados']
        self.assertEqual({v['cep_publicado'] for v in vias}, {'75652-738', '75652-742', '75652-750'})

    def test_arca_de_noe_preserva_grafias_e_esquinas(self):
        for nome, fim in [('Rua Joaquina Alves Coutino', 394), ('Rua Joaquina Alves Coutinho', 394),
                          ('Rua Joaquim Alves Coutinho', 394), ('Avenida José Pereira', 372),
                          ('Rua Francisco Rosa Campos', 384), ('Avenida do Trabalhador', 380),
                          ('Rua HF', 410), ('Rua HP', 404), ('Rua WN', 378), ('Rua KM', 376)]:
            with self.subTest(nome=nome):
                resposta = self.ler_json('/api/consulta', q=nome + ', Setor Arca de Noé')
                self.assertEqual(resposta['criterio'], 'texto')
                via, = resposta['resultados']
                self.assertEqual(via['cep_publicado'], f'75654-{fim}')
                if fim == 394:
                    self.assertTrue(any(f.get('pdf_prefeitura_assinado') and f['pagina'] == 2
                                        and '4.224' in f['titulo'] for f in via['fontes_de_trecho']))
        for fim in range(370, 411, 2):
            with self.subTest(cep=fim):
                via, = self.ler_json('/api/consulta', q=f'75654-{fim}')['resultados']
                self.assertEqual(via['bairro'], 'Setor Arca de Noé')
                self.assertTrue(any('000121_MSU.pdf' in f['url'] for f in via['fontes_de_trecho']))
                if fim == 370:
                    self.assertIn('Presidente Getúlio Vargas', via['nota_trecho'])
                    self.assertIn('Jadir Machado da Silva', via['nota_trecho'])

    def test_pomares_preserva_os_ceps_na_divisa_dos_ipes(self):
        for nome, fim in [('Avenida Perimetral 1', 296), ('Via Perimetral 1', 296),
                          ('Avenida do Trabalhador', 310), ('Avenida dos Trabalhadores', 310),
                          ('Rua 2', 300), ('Rua 6', 308)]:
            with self.subTest(nome=nome):
                via, = self.ler_json('/api/consulta', q=nome + ', Setor Sul dos Pomares')['resultados']
                self.assertEqual(via['cep_publicado'], f'75654-{fim}')
                fontes = via['fontes_de_trecho']
                self.assertTrue(any('10-21-Edital' in f['url'] and f['pagina'] == 22 for f in fontes))
                self.assertTrue(any(f.get('pdf_prefeitura_assinado') and f['pagina'] == 2 for f in fontes))
        ri, = self.ler_json('/api/consulta', q='Rua RI-5')['resultados']
        self.assertEqual(ri['cep_publicado'], '75654-422')
        self.assertFalse(self.ler_json('/api/consulta', q='Rua RI-5, Setor Sul dos Pomares')['resultados'])

    def test_ipes_distingue_as_quatro_vias_da_quadra_10(self):
        for termo, fim in [('RI-1', 444), ('Rua RI1A', 442), ('R. RI-01 A', 442),
                           ('RI-2', 438), ('Rua RI02A', 440), ('RI-2-A', 440)]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo + ', Jardim dos Ipês')['resultados']
                self.assertEqual(via['cep_publicado'], f'75654-{fim}')
                self.assertEqual(via['bairro'], 'Residencial dos Ipês')
                self.assertTrue(any('PROJETO-MEIO-FIO' in f['url'] for f in via['fontes_de_trecho']))
        self.assertEqual(self.ler_json('/api/consulta', q='Residencial Jardim dos Ipês')['total'], 13)
        for termo, esperados in [('Rua RI-8', {'75654-436', '75654-500'}),
                                 ('Via Perimetral 1', {'75654-420', '75654-296'})]:
            itens = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual({v['cep_publicado'] for v in itens}, esperados)

    def test_aldeia_e_ri_16_nao_herdam_ceps_das_vias_vizinhas(self):
        for numero in range(1, 14):
            dados = self.ler_json('/api/consulta', q=f'Rua RA-{numero}, Aldeia')
            self.assertEqual(dados['resultados'], [])
            item, = dados['referencias_historicas']
            self.assertEqual(item['nome'], f'Rua RA-{numero}')
            self.assertEqual(item['tipo_fonte'], 'planta municipal')
            self.assertNotIn('cep_publicado', item)
        for termo in ('RA8', 'Rua RA-08 Residencial Aldeia'):
            item, = self.ler_json('/api/consulta', q=termo)['referencias_historicas']
            self.assertIn('Eduval', item['nota'])
        dados = self.ler_json('/api/consulta', q='RI-16', bairro='Residencial dos Ipês')
        self.assertEqual(dados['resultados'], [])
        nota, = dados['referencias_historicas']
        self.assertTrue(nota['fontes'][0]['pdf_camara_assinado'])
        self.assertIn('art. 1º', nota['fontes'][0]['titulo'])
        self.assertIn('10-A', nota['nota'])
        for termo in ('RA-8, Residencial dos Ipês', 'Rua RA-8, CEP 75654-500',
                      'RI-16, Aldeia', 'Rua RI-16, CEP 75654-432'):
            dados = self.ler_json('/api/consulta', q=termo)
            self.assertNotIn('referencias_historicas', dados)
            self.assertEqual(dados['resultados'], [])

    def test_lair_sugere_loir_sem_criar_vinculo_historico(self):
        for termo in ('Rua Lair Carneiro de Castro', 'Lair Carneiro de Castro, Jardim Helena'):
            dados = self.ler_json('/api/consulta', q=termo)
            self.assertEqual(dados['criterio'], 'aproximada')
            via, = dados['resultados']
            self.assertEqual(via['cep_publicado'], '75654-694')
            self.assertIn('007/004', via['nota_trecho'])
            self.assertFalse(via.get('nomes_historicos'))
        oficial = self.ler_json('/api/consulta', q='Rua Loir Carneiro de Castro')
        self.assertEqual(oficial['criterio'], 'texto')
        self.assertEqual(oficial['resultados'][0]['trecho_id'], via['trecho_id'])
        for sufixo in (', Centro', ', CEP 75654-692'):
            self.assertFalse(self.ler_json('/api/consulta', q='Rua Lair Carneiro de Castro' + sufixo)['resultados'])

    def test_solar_do_bosque_e_jardim_helena_preservam_os_dois_ceps_da_sb8(self):
        vias = self.ler_json('/api/consulta', q='Rua SB-08')['resultados']
        self.assertEqual({(v['bairro'], v['cep_publicado']) for v in vias},
                         {('Jardim Helena', '75654-708'), ('Setor Solar do Bosque', '75654-728')})
        for termo, fim in [('Rua SB-02', 726), ('Rua SB O5', 720), ('Rua SB-7', 714),
                           ('Rua SB-7A', 716), ('Rua SB-8, Jardim Helena', 708)]:
            via, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(via['cep_publicado'], f'75654-{fim}')
            self.assertTrue(via['fontes_de_trecho'] and via['nota_trecho'])

    def test_queridinha_da_planta_e_da_lista_sao_a_mesma_ficha(self):
        via, = self.ler_json('/api/consulta', q='Rua da Queridinha')['resultados']
        postal, = self.ler_json('/api/consulta', q='Rua Queridinha')['resultados']
        self.assertEqual(via['trecho_id'], postal['trecho_id'])
        self.assertEqual(via['cep_publicado'], '75654-582')
        self.assertFalse(via['historico_nomes'])
        self.assertIn('planta-morrinhos-2025', [h['fonte_id'] for h in via['nomes_historicos']])
        self.assertIn('17 e 18', via['nota_trecho'])

    def test_parque_das_laranjeiras_distingue_as_faces_e_os_bairros(self):
        for fim in range(560, 585, 2):
            via, = self.ler_json('/api/consulta', q=f'75654-{fim}')['resultados']
            self.assertEqual(via['bairro'], 'Parque das Laranjeiras')
            self.assertTrue(via['nota_trecho'] and via['fontes_de_trecho'])
        for termo, ceps in [('Rua das Orquídeas', {'75654-568', '75654-592'}),
                           ('Av. Dr. Eduval Pereira Maia', {'75654-566', '75654-698'}),
                           ('Rua RI-8', {'75654-436', '75654-500'})]:
            vias = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, ceps)
        via, = self.ler_json('/api/consulta', q='Rua das Hortências')['resultados']
        self.assertEqual(via['cep_publicado'], '75654-572')
        self.assertIn('094/003', via['nota_trecho'])

    def test_santa_terezinha_distingue_os_dois_tracados_da_rua_7(self):
        for numero, etapa, cep in [('1', 'I', '75654-594'), ('6', 'II', '75654-618')]:
            termo = f'Rua {numero}, Jardim Santa Terezinha {etapa}'
            via, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(via['cep_publicado'], cep)
            self.assertFalse(via['historico_nomes'])
            self.assertIn('ibge-0024-2010', [h['fonte_id'] for h in via['nomes_historicos']])
        oeste, = self.ler_json('/api/consulta', q='75654-626')['resultados']
        self.assertIn('Delfino Curado', oeste['nota_trecho'])
        self.assertFalse(oeste['nomes_historicos'])

    def test_santa_terezinha_preserva_etapas_e_ressalvas(self):
        for fim in (550, 590, 610, 680, 596, 601, 616, 682):
            via, = self.ler_json('/api/consulta', q=f'75654-{fim}')['resultados']
            self.assertTrue(via['nota_trecho'] and via['fontes_de_trecho'])
            if fim == 550:
                self.assertIn('quadra 040', via['nota_trecho'])
            if fim == 601:
                self.assertFalse(via['historico_nomes'])
            if fim == 682:
                self.assertIn('Magnon', via['nota_trecho'])

    def test_fernando_barbosa_preserva_os_trechos_e_a_antiga_250(self):
        resultados = self.ler_json('/api/consulta', q='Avenida Coronel Fernando Barbosa')['resultados']
        por_cep = {via['cep_publicado']: via for via in resultados}
        self.assertEqual(set(por_cep), {
            '75650-002', '75652-302', '75652-320', '75652-360', '75652-440', '75652-470',
            '75654-072', '75654-204', '75654-280', '75654-290', '75654-522', '75654-530',
            '75654-550', '75654-560', '75654-590', '75654-610', '75654-680',
        })
        self.assertTrue(all(v['nota_trecho'] and v['fontes_de_trecho'] for v in resultados))
        self.assertIn('Rua 5', por_cep['75652-302']['nota_trecho'])
        self.assertIn('Avenida 250', por_cep['75654-204']['nota_trecho'])
        self.assertFalse(por_cep['75654-204']['historico_nomes'])
        self.assertTrue(por_cep['75654-072']['historico_nomes'])
        b1, = self.ler_json('/api/consulta', q='75654-202')['resultados']
        self.assertIn('Igreja São José Operário', b1['nota_trecho'])

    def test_paralelas_da_lei_1333_nao_substituem_numeradas_a_leste(self):
        for n, romana, cep, outro in [('2', 'II', '75652-306', '75652-280'),
                                      ('3', 'III', '75652-308', '75652-290')]:
            with self.subTest(romana=romana):
                resultados = self.ler_json('/api/consulta', q=f'Rua {n}, Setor São Pedro')['resultados']
                por_cep = {v['cep_publicado']: v for v in resultados}
                self.assertEqual(set(por_cep), {cep, outro})
                self.assertFalse(por_cep[outro]['historico_nomes'])
                via, = self.ler_json('/api/consulta', q=f'Rua {romana}, Setor São Pedro')['resultados']
                self.assertEqual(via['trecho_id'], por_cep[cep]['trecho_id'])
                self.assertEqual(via['nome_exibicao'], f'Rua {romana}')
                ato, = via['historico_nomes']
                self.assertEqual(ato['nome_atribuido'], f'Rua {n}')
                self.assertTrue(ato['pdf_camara_assinado'])
                self.assertTrue(ato['ficha_prefeitura'].endswith('=2453'))
                self.assertIsNone(ato['data_publicacao'])
                self.assertIsNone(ato['vigencia_desde'])

    def test_rua_1_de_sao_pedro_e_faces_da_gumercindo(self):
        for termo, cep in [('Rua 1, Setor São Pedro', '75652-272'), ('Rua I, Setor São Pedro', '75652-304'),
                           ('Rua 1, Vila Nunes', '75650-009')]:
            via, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(via['cep_publicado'], cep)
            self.assertFalse(via['historico_nomes'])
            self.assertTrue(via['nota_trecho'])
        vias = self.ler_json('/api/consulta', q='Rua Gumercindo Inocêncio de Oliveira')['resultados']
        self.assertEqual({v['cep_publicado']: len(v['historico_nomes']) for v in vias},
                         {'75652-124': 1, '75652-276': 0})
        self.assertTrue(all('São Pedro' in v['nota_trecho'] for v in vias))

    def test_sao_pedro_ruas_6_e_8_preservam_a_divergencia_da_planta(self):
        for numero, bairro, cep in [(6, 'Setor São Pedro', '75652-282'),
                                    (8, 'Setor São Pedro', '75652-274'),
                                    (8, 'Jardim Santa Fé', '75652-122')]:
            with self.subTest(cep=cep):
                via, = self.ler_json('/api/consulta', q=f'Rua {numero}, {bairro}')['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                self.assertFalse(via['historico_nomes'])
                self.assertIn('Rua 1' if numero == 8 else 'Rua 8', via['nota_trecho'])
                self.assertTrue(any('1.421/1996' in f['titulo'] for f in via['fontes_de_trecho']))

    def test_viela_1_e_rua_4_em_lados_opostos_da_rua_7(self):
        for nome, fim in [('Viela 1', '284'), ('Rua 4', '292'), ('Rua 5', '296'),
                          ('Rua 7', '286'), ('Avenida E', '294')]:
            with self.subTest(nome=nome):
                via, = self.ler_json('/api/consulta', q=f'{nome}, Setor São Pedro')['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertIn('Rua 7', via['nota_trecho'])
                self.assertFalse(via['historico_nomes'])
                if nome == 'Viela 1':
                    self.assertIn('1.664/1999', via['nota_trecho'])
                    self.assertTrue(any(f['url'].endswith('521380605000009.pdf')
                                        for f in via['fontes_de_trecho']))

    def test_manoel_mendonca_preserva_rua_e_morro_na_mesma_ficha(self):
        for termo in ('Rua Manoel Mendonça', 'Morro Manoel Mendonça', '75652-200'):
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['trecho_id'], '49dbd94f-c634-5010-b435-2a1d5142130e')
                self.assertEqual(via['nome_postal_publicado'], 'Rua Manoel Mendonça')
                self.assertEqual(via['cep_publicado'], '75652-200')
                self.assertEqual(via['conferencia_correios'], 'confirmado')
                self.assertIn('Morro Manoel Mendonça', via['nota_trecho'])
                self.assertFalse(via['historico_nomes'])
                self.assertEqual({s['nome_original'] for s in via['observacoes_postais']},
                                 {'Morro Manoel Mendonça', 'Rua Manoel Mendonça'})
        oeste, = self.ler_json('/api/consulta', q='Rua Prefeito Manoel Lemos de Mendonça')['resultados']
        self.assertEqual(oeste['cep_publicado'], '75650-042')

    def test_passagem_cristo_nao_recebe_trecho_por_exclusao(self):
        via, = self.ler_json('/api/consulta', q='Passagem de Pedestre, Cristo Redentor II')['resultados']
        self.assertEqual(via['cep_publicado'], '75652-158')
        self.assertIn('1.667/1999', via['nota_trecho'])
        self.assertFalse(via['historico_nomes'])
        self.assertTrue(any('lei/id=2114' in f.get('ficha_prefeitura', '') for f in via['fontes_de_trecho']))

    def test_ermelinda_tres_bairros_e_isabela_em_ficha_propria(self):
        vias = self.ler_json('/api/consulta', q='Rua Ermelinda Gonzaga de Aquino')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias], ['75652-007', '75652-100', '75652-140'])
        self.assertTrue(all(v['nota_trecho'] and v['fontes_de_trecho'] for v in vias))
        alameda, = self.ler_json('/api/consulta', q='Alameda Isabela Cândido')['resultados']
        self.assertEqual(alameda['cep_publicado'], '75652-101')
        self.assertIn('029/015', alameda['nota_trecho'])

    def test_avenida_f_encontra_cinco_bairros_sem_estender_a_lei(self):
        vias = self.ler_json('/api/consulta', q='Avenida F')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias],
                              ['75652-' + fim for fim in ('126', '180', '288', '324', '370')])
        for via in vias:
            if via['cep_publicado'] == '75652-126':
                self.assertTrue(via['historico_nomes'])
            else:
                self.assertFalse(via['historico_nomes'])
                self.assertIn('Avenida F', [n['nome'] for n in via['nomes_historicos']])

    def test_avenida_f_respeita_bairro_e_nao_inclui_rua_f(self):
        for bairro, fim in [('Cristo Redentor', '180'), ('Setor São Pedro', '288'),
                            ('Cordeiro', '324'), ('Aeroporto II', '370')]:
            with self.subTest(bairro=bairro):
                via, = self.ler_json('/api/consulta', q='Av. F, ' + bairro)['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertTrue(via['nota_trecho'])
        rua, = self.ler_json('/api/consulta', q='Rua F Vila Bela')['resultados']
        self.assertEqual(rua['cep_publicado'], '75654-006')

    def test_beraldino_jesuino_distingue_as_etapas_e_a_vicente(self):
        ruas = self.ler_json('/api/consulta', q='Rua Beraldino Jesuíno')['resultados']
        self.assertCountEqual([r['cep_publicado'] for r in ruas], ['75652-184', '75652-148'])
        via, = self.ler_json('/api/consulta', q='Rua Beraldino Jesuíno Cristo Redentor II')['resultados']
        self.assertEqual(via['cep_publicado'], '75652-148')
        self.assertIn('quadra 63', via['nota_trecho'])
        self.assertTrue(any(f['url'].endswith('/PROJETO-6.pdf') for f in via['fontes_de_trecho']))
        outras = self.ler_json('/api/consulta', q='Rua Beraldino Vicente de Souza')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in outras], ['75652-366', '75652-446', '75652-482'])

    def test_bv_romano_preserva_os_trechos_da_bv_1(self):
        def resultados(nome):
            return self.ler_json('/api/consulta', q=nome)['resultados']
        ruas = resultados('Rua BV-1')
        self.assertEqual(len(ruas), 9)
        for termo in ('Rua BV I', 'R. BV I', 'BV I', 'Rua BV-01'):
            with self.subTest(termo=termo):
                self.assertCountEqual([r['trecho_id'] for r in ruas],
                                      [r['trecho_id'] for r in resultados(termo)])
        self.assertEqual({r['cep_publicado'] for r in resultados('Rua BV I Setor Cordeiro')},
                         {'75652-500', None})

    def test_bv_1_preserva_ramais_e_josina(self):
        for nome, fim in [('Rua BV-1B', '632'), ('Rua BV-1A', '622'),
                          ('Rua Josina Barbosa de Freitas', '478'), ('75652-500', '500')]:
            with self.subTest(nome=nome):
                resultados = self.ler_json('/api/consulta', q=nome)['resultados']
                if fim == '500':
                    self.assertCountEqual([v['cep_publicado'] for v in resultados], ['75652-500', None])
                via, = [v for v in resultados if v['cep_publicado']]
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                if fim in ('478', '500'):
                    self.assertIn('Josina Barbosa de Freitas', via['nota_trecho'])
                    self.assertTrue(via['fontes_de_trecho'])

    def test_professor_jose_candido_preserva_as_fontes_por_bairro(self):
        ruas = self.ler_json('/api/consulta', q='Rua Professor José Cândido')['resultados']
        notas = {v['cep_publicado']: v['nota_trecho'] for v in ruas}
        self.assertEqual(set(notas), {'75652-354', '75652-194'})
        self.assertIn('consulta dos Correios', notas['75652-354'])
        self.assertIn('São Pedro', notas['75652-194'])
        self.assertTrue(all(v['fontes_de_trecho'] for v in ruas))

    def test_cordeiro_preserva_os_nomes_do_edital_e_da_planta(self):
        for nome, fim in [('Rua David Troncoso Carrera', '328'), ('Rua Davi Troncoso Carrera', '328'),
                          ('Rua da AABB', '322'), ('Rua José Elias Borges, Setor Cordeiro', '322'),
                          ('Rua Pedro Braga', '332'), ('Rua José Daniel da Silva', '326')]:
            with self.subTest(nome=nome):
                via, = self.ler_json('/api/consulta', q=nome)['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                if fim == '322':
                    self.assertIn('Rua da AABB', [n['nome'] for n in via['nomes_historicos']])
                    self.assertTrue(via['historico_nomes'])
                else:
                    self.assertFalse(via['historico_nomes'])
        oeste, = self.ler_json('/api/consulta', q='Rua Pedro José Braga')['resultados']
        self.assertEqual(oeste['cep_publicado'], '75650-022')
        dimas = self.ler_json('/api/consulta', q='Rua Dimas Vítor de Souza')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in dimas], ['75652-367', '75652-330'])

    def test_cordeiro_limita_os_bairros_anteriores_as_fichas_conferidas(self):
        for bairro, ceps in [('Desmembramento Doutor Adedimas', {320, 322, 324, 326, 328, 330, 332, 336}),
                             ('Setor Cristina', {380, 382, 384, 386})]:
            vias = self.ler_json('/api/consulta', q=bairro)['resultados']
            self.assertCountEqual([v['cep_publicado'] for v in vias], [f'75652-{n}' for n in ceps])
        for termo in ['Rua 2, Setor Cristina, 75652-384', 'Rua 3, Setor Cristina, 75652-386',
                      'Rua Davi Troncoso Carrera, Adedimas, 75652-344', 'Rua 1 Setor Cordeiro II']:
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'], termo)

    def test_cristina_inversao_na_planta_nao_troca_os_ceps(self):
        for n, fim in [(1, 382), (2, 386), (3, 384)]:
            for bairro in ['Cristina', 'Setor Cristina', 'Setor Cordeiro']:
                via, = self.ler_json('/api/consulta', q=f'Rua {n} {bairro}')['resultados']
                self.assertEqual(via['cep_publicado'], f'75652-{fim}')
                if n != 1:
                    self.assertIn('inverte', via['nota_trecho'])
        viela, = self.ler_json('/api/consulta', q='Viela MV-1 Setor Cristina')['resultados']
        self.assertEqual(viela['cep_publicado'], '75652-380')
        ramal, = self.ler_json('/api/consulta', q='Rua MV-1A')['resultados']
        self.assertEqual(ramal['cep_publicado'], '75652-434')

    def test_aeroporto_ii_grafias_de_irenea_na_mesma_ficha(self):
        grafias = ['Rua Irinea de Freitas Chaves', 'Rua Irinéia de Freitas Chaves']
        ids = set()
        for nome in grafias + ['Rua Irenéa de Freitas Chaves']:
            via, = self.ler_json('/api/consulta', q=nome)['resultados']
            self.assertEqual(via['cep_publicado'], '75652-372')
            self.assertCountEqual([n['nome'] for n in via['nomes_historicos']], grafias)
            self.assertFalse(via['historico_nomes'])
            ids.add(via['trecho_id'])
        self.assertEqual(len(ids), 1)

    def test_geraldino_e_rodrigo_preservam_os_limites_postais(self):
        vias = self.ler_json('/api/consulta', q='Rua Geraldino de Freitas')['resultados']
        notas = {v['cep_publicado']: v['nota_trecho'] for v in vias}
        self.assertEqual(set(notas), {'75652-564', '75652-362', '75652-352'})
        self.assertIn('007/001', notas['75652-564'])
        self.assertIn('003/002', notas['75652-362'])
        self.assertIn('quadra A-2', notas['75652-352'])
        via, = self.ler_json('/api/consulta', q='Rua Rodrigo Freitas de Moraes')['resultados']
        self.assertEqual(via['cep_publicado'], '75652-336')
        self.assertIn('75652-342', via['nota_trecho'])
        self.assertFalse(self.ler_json('/api/consulta', q='75652-342')['resultados'])

    def test_correia_bueno_grafias_preservam_jonas_e_casimiro(self):
        for termo, fim in [('Rua Doutor Guilherme Xavier de Almeida', '570'),
                           ('Rua Maria Amabine de Morais', '556'),
                           ('Rua Cassimiro Luiz Ferreira', '554'),
                           ('Rua Casimiro Luiz Ferreira', '554'),
                           ('Rua Jonas Romano', '552')]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertFalse(via['historico_nomes'])

    def test_portugal_bv_3_e_hadassa_preservam_quatro_ceps(self):
        for termo in ('Rua BV-03', 'Rua BV-3'):
            vias = self.ler_json('/api/consulta', q=termo)['resultados']
            notas = {v['cep_publicado']: v['nota_trecho'] for v in vias}
            self.assertEqual(set(notas), {'75652-770', '75652-464', '75652-654', '75652-594'})
            self.assertIn('item 28', notas['75652-770'])
            self.assertIn('017/004', notas['75652-464'])
        eurico, = self.ler_json('/api/consulta', q='75652-467')['resultados']
        self.assertIn('Falta localizar', eurico['nota_trecho'])
        self.assertFalse(eurico['historico_nomes'])

    def test_portugal_fc_3_nao_estende_a_lei_a_todos_os_ceps(self):
        vias = self.ler_json('/api/consulta', q='Rua FC-3')['resultados']
        self.assertEqual(len(vias), 5)
        self.assertCountEqual([v['cep_publicado'] for v in vias if v['historico_nomes']],
                              ['75652-366', '75652-446', '75652-482'])
        por_cep = {v['cep_publicado']: v['nota_trecho'] for v in vias}
        self.assertIn('044/003', por_cep['75652-365'])
        self.assertIn('Carmem Lúcia', por_cep['75652-334'])

    def test_portugal_fc_5_preserva_as_faces_e_o_prolongamento(self):
        vias = self.ler_json('/api/consulta', q='Rua FC-5')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias],
                              [None, '75652-390', '75652-580', '75652-460', '75652-369',
                               '75652-348', '75652-448', '75652-486'])
        por_cep = {v['cep_publicado']: v for v in vias}
        self.assertIn('017/001', por_cep['75652-460']['nota_trecho'])
        self.assertIn('213 metros', por_cep['75652-369']['nota_trecho'])
        self.assertTrue(any(f.get('pdf_prefeitura_assinado') and f.get('pagina') == 3
                            for f in por_cep['75652-369']['fontes_de_trecho']))
        self.assertIn('quadra municipal 15', por_cep['75652-486']['nota_trecho'])

    def test_bela_vista_transversais_preservam_ceps_das_duas_etapas(self):
        for n, leste, oeste in [(6, '656', '590'), (7, '658', '592'), (8, '660', '596'),
                                (9, '662', '598'), (10, '664', '600'), (11, '666', '602')]:
            with self.subTest(rua=n):
                vias = self.ler_json('/api/consulta', q=f'Rua BV-{n}')['resultados']
                self.assertEqual(len(vias), 2)
                self.assertEqual({v['bairro']: v['cep_publicado'] for v in vias},
                                 {'Jardim Bela Vista': '75652-' + leste, 'Jardim Bela Vista II': '75652-' + oeste})
                for v in vias:
                    self.assertIn('BV-3', v['nota_trecho'])
                    self.assertFalse(v['historico_nomes'])

    def test_bela_vista_letras_e_fontes_das_quadras(self):
        for nome, fim in [('BV 1-A', '622'), ('BV-1B', '632'), ('Rua BV-2B', '636'),
                          ('BV 3B', '634'), ('Rua BV-11A', '668'), ('BV 14-A', '676')]:
            with self.subTest(nome=nome):
                via, = self.ler_json('/api/consulta', q=nome)['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertTrue(via['nota_trecho'])
                fontes = via['fontes_de_trecho']
                if fim == '622':
                    self.assertTrue(any(f.get('pdf_prefeitura_assinado') and f['ficha_prefeitura'].endswith('=735')
                                        for f in fontes))
                if fim == '668':
                    self.assertIn('sem confirmação', via['nota_trecho'])
                    self.assertTrue(any(f.get('pdf_camara_assinado') and f['ficha_prefeitura'].endswith('=860')
                                        for f in fontes))
                    self.assertFalse(via['historico_nomes'])

    def test_bela_vista_e_portugal_variante_avenida_ja_vinculada(self):
        vias = self.ler_json('/api/consulta', q='Avenida Geraldo José de Souza')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias], ['75652-462', '75652-652'])
        for via in vias:
            self.assertIn('mesma ficha', via['historico_nomes'][0]['nota'])
            self.assertNotIn('permanece separada', via['historico_nomes'][0]['nota'])

    def test_pedro_nunes_tres_bairros_sem_incluir_a_avenida_coronel(self):
        vias = self.ler_json('/api/consulta', q='Rua Doutor Pedro Nunes')['resultados']
        self.assertEqual({v['bairro']: v['cep_publicado'] for v in vias}, {
            'Centro': '75650-142', 'Jardim Santa Fé': '75652-110', 'São Francisco de Assis': '75650-172'})
        for via in vias:
            self.assertTrue(any('novas-regras-de-transito' in f['url'] for f in via['fontes_de_trecho']))

    def test_felicio_chaves_limita_lei_da_rua_11_ao_oeste(self):
        vias = self.ler_json('/api/consulta', q='Rua Professor Felício Chaves')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias],
                              ['75650-011', '75650-026', '75652-120', '75652-144'])
        for via in vias:
            self.assertEqual(bool(via['historico_nomes']), via['cep_publicado'] == '75650-026')
        for nome, cep in [('Rua 11', '75652-119'), ('Rua Professor Felício Chaves', '75652-120')]:
            via, = self.ler_json('/api/consulta', q=nome + ', Jardim Santa Fé')['resultados']
            self.assertEqual(via['cep_publicado'], cep)
            self.assertIn('Avenida D', via['nota_trecho'])

    def test_santa_fe_quadras_da_rua_25_e_nomes_anteriores(self):
        for nome, fim in [('Rua 25', '118'), ('Rua 9', '124'), ('Avenida D', '112'), ('Avenida F', '126')]:
            with self.subTest(nome=nome):
                via, = self.ler_json('/api/consulta', q=nome + ', Jardim Santa Fé')['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertTrue(via['nota_trecho'])
                if fim == '118':
                    self.assertTrue(any(f.get('ficha_prefeitura', '').endswith('id=1724')
                                        and f.get('pdf_prefeitura_assinado') for f in via['fontes_de_trecho']))

    def test_jose_jesuino_ruas_jj_preservam_ceps_distintos(self):
        for numero, fim in enumerate(('078', '080', '088', '082', '084', '090', '092', '094'), 4):
            with self.subTest(numero=numero):
                via, = self.ler_json('/api/consulta', q=f'Rua JJ-{numero:02}')['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertTrue(via['nota_trecho'])
                if numero in (4, 7):
                    self.assertIn('JJ 07', via['nota_trecho'])
                if numero == 11:
                    self.assertIn('Sem denominação 4', via['nota_trecho'])

    def test_olyntho_osvaldo_tres_grafias_sem_renomeacao_presumida(self):
        por_cep, = self.ler_json('/api/consulta', q='75652-000')['resultados']
        for nome in ('Rua Osvaldo Rodrigues dos Santos', 'Rua Osvaldo R de Souza', 'Rua Osvaldo de Souza'):
            with self.subTest(nome=nome):
                via, = self.ler_json('/api/consulta', q=nome)['resultados']
                self.assertEqual(via['trecho_id'], por_cep['trecho_id'])
                self.assertIn(nome, via['nota_trecho'])
                self.assertFalse(via['historico_nomes'])

    def test_jose_jesuino_e_olyntho_preservam_os_dois_ceps_por_eixo(self):
        for nome, finais in [('Rua Maria Ferreira de Souza', ('002', '086')),
                             ('Rua Antônio Rosa Ribeiro Falcão', ('004', '096'))]:
            with self.subTest(nome=nome):
                vias = self.ler_json('/api/consulta', q=nome)['resultados']
                self.assertCountEqual([v['cep_publicado'] for v in vias], ['75652-' + f for f in finais])
                for via in vias:
                    self.assertIn('lado ou numeração', via['nota_trecho'])

    def test_santa_fe_rua_27_tem_quatro_ceps_e_uma_anotacao_na_planta(self):
        vias = self.ler_json('/api/consulta', q='Rua 27')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias],
                              ['75652-114', '75652-074', '75652-006', '75650-170'])
        for termo, cep in [('Rua 27, Jardim Santa Fé', '75652-114'),
                           ('Rua 27, Setor José Jesuíno Filho', '75652-074'),
                           ('Rua 27 (Avenida)', '75652-006'),
                           ('Rua 27, São Francisco de Assis', '75650-170')]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                self.assertTrue(via['nota_trecho'])
                if cep == '75650-170':
                    self.assertTrue(any(f.get('pdf_camara_assinado') and f['pagina'] == 2
                                        for f in via['fontes_de_trecho']))
        self.assertFalse(self.ler_json('/api/consulta', q='Rua 27 (Avenida) 75652-114')['resultados'])

    def test_santa_fe_limites_e_nomes_sem_vinculo_automatico(self):
        for termo, fim in [('Rua 26, Jardim Santa Fé', '116'), ('Rua 28, Jardim Santa Fé', '128'),
                           ('Rua 11, Jardim Santa Fé', '119'), ('Rua 08, Jardim Santa Fé', '122'),
                           ('JJ-02', '072'), ('Rua JJ 3', '076')]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['cep_publicado'], '75652-' + fim)
                self.assertFalse(via['historico_nomes'])
                if fim == '128':
                    self.assertIn('Rua 18', via['nota_trecho'])
                    self.assertTrue(any(f.get('pdf_camara_assinado') and '3.180' in f['titulo']
                                        for f in via['fontes_de_trecho']))
                    self.assertTrue(any(f.get('url') == '/fontes/mapas/521380605000008.pdf'
                                        for f in via['fontes_de_trecho']))
        self.assertFalse(self.ler_json('/api/consulta', q='Rua 18, Jardim Santa Fé')['resultados'])

    def test_rua_29_limita_jj_1_a_jose_jesuino(self):
        vias = self.ler_json('/api/consulta', q='Rua 29')['resultados']
        self.assertCountEqual([v['cep_publicado'] for v in vias],
                              ['75652-070', '75652-130', '75652-196', '75652-325'])
        por_cep = {v['cep_publicado']: v for v in vias}
        self.assertIn('Falta localizar', por_cep['75652-325']['nota_trecho'])
        for termo in ('JJ1', 'Rua JJ-01', 'Rua 29 ou JJ-1', 'JJ-1, Setor José Jesuíno Filho'):
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['trecho_id'], por_cep['75652-070']['trecho_id'])
                self.assertFalse(via['historico_nomes'])
        for termo in ('Rua JJ-1, Jardim Santa Fé', 'JJ1 75652-325', 'Rua JJ-1, Setor Cristo Redentor'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])
        outra, = self.ler_json('/api/consulta', q='Rua JJ-10')['resultados']
        self.assertEqual(outra['cep_publicado'], '75652-092')

    def test_cristo_redentor_grafia_fiscal_e_duas_esquinas_da_quadra_21(self):
        for termo, cep, trecho in [('Rua Dr. Sylvio de Mello', '75652-192', 'CR-3'),
                                   ('Sílvio de Melo', '75652-192', 'CR-3'),
                                   ('Rua Antônio Carneiro', '75652-188', 'quadra 21'),
                                   ('Rua Joviano Antônio Fernandes', '75652-202', 'quadra 21')]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                self.assertIn(trecho, via['nota_trecho'])
                self.assertFalse(via['historico_nomes'])
                self.assertTrue(any(f.get('pdf_camara_assinado') and f.get('pagina') == 5
                                    for f in via['fontes_de_trecho']))
                if cep != '75652-192':
                    self.assertTrue(any(f.get('pdf_prefeitura_assinado') and
                                        f.get('ficha_prefeitura', '').endswith('=681')
                                        for f in via['fontes_de_trecho']))

    def test_cristo_redentor_lotes_doados_e_variantes_documentadas(self):
        for termo, fim in [('Rua 01, Cristo Redentor II', 164), ('Rua 2, Cristo Redentor II', 166),
                           ('Rua Divino Bidon', 168), ('R. Francisco V. Alves', 170),
                           ('Francisco V Alves Cristo Redentor 2', 170), ('Rua Francisco Vinuto Alves', 170)]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['cep_publicado'], f'75652-{fim}')
                self.assertIn('memorial', via['nota_trecho'])
                self.assertTrue(any(f.get('pagina') == 21 for f in via['fontes_de_trecho']))
                self.assertFalse(via['historico_nomes'])
        for termo in ('Rua Francisco V Alves, Centro', 'Francisco V Alves 75652-168'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])

    def test_cristo_redentor_alameda_jonas_preserva_quatro_ceps(self):
        for termo in ('Alameda Jonas Inocêncio de Oliveira', 'Al. Jonas Inocêncio Oliveira'):
            vias = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertCountEqual([v['cep_publicado'] for v in vias],
                                  ['75652-071', '75652-134', '75652-142', '75652-190'])
        via, = self.ler_json('/api/consulta', q='Jonas Inocêncio Oliveira, Cristo Redentor II')['resultados']
        self.assertEqual(via['cep_publicado'], '75652-142')
        self.assertIn('quadra 41', via['nota_trecho'])
        self.assertEqual({f['ficha_prefeitura'].split('=')[-1] for f in via['fontes_de_trecho']
                          if f.get('pdf_prefeitura_assinado') and '2022' in f['titulo']}, {'368', '369'})

    def test_cristo_redentor_separa_as_etapas_e_as_ruas_numeradas(self):
        for termo, fim in [('CR-03, Cristo Redentor II', 151), ('CR2 Cristo Redentor 2', 150),
                           ('CR-3, Jardim Santa Fé', 132), ('CR-3, Setor Cristo Redentor', 182),
                           ('Rua 2, Cristo Redentor II', 166), ('CR-10, Setor Cristo Redentor 2ª Etapa', 174),
                           ('Rua CR 11, Cristo Redentor Segunda Etapa', 176)]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(via['cep_publicado'], f'75652-{fim}')
                if fim in (151, 132):
                    self.assertFalse(via['historico_nomes'])
        for termo in ('CR-3 Cristo Redentor II 75652-150', 'CR-5, Cristo Redentor II 75652-208'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])

    def test_cristo_redentor_preserva_ceps_e_fontes_de_localizacao(self):
        for i, finais in enumerate([(146, 204), (150, 206), (132, 151, 182), (153, 198),
                                    (152, 208), (156, 210), (160,), (162,), (172,), (174,), (176,)], 1):
            with self.subTest(rua=i):
                vias = self.ler_json('/api/consulta', q=f'Rua CR-{i}')['resultados']
                self.assertEqual({v['cep_publicado'] for v in vias}, {f'75652-{n}' for n in finais})
                for v in vias:
                    self.assertTrue(v['nota_trecho'])
                    if i in (10, 11):
                        self.assertIn('quadra 47', v['nota_trecho'])
                        self.assertTrue(any(f.get('pdf_prefeitura_assinado') and
                                            f.get('ficha_prefeitura', '').endswith('id=3173')
                                            for f in v['fontes_de_trecho']))
                        self.assertFalse(v['historico_nomes'])

    def test_zeze_romano_recupera_so_as_duas_referencias_postais_documentadas(self):
        for termo in ('Zezé Romano', 'Desmembramento Zeze Romano'):
            vias = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, {'75652-740', '75652-742'})
            for via in vias:
                atual, = self.ler_json('/api/consulta', q=via['cep_publicado'])['resultados']
                self.assertEqual(via['trecho_id'], atual['trecho_id'])
                self.assertEqual(via['bairro'], 'Setor Cordeiro II')
                self.assertIn('Desmembramento Zezé Romano', via['nota_trecho'])
                self.assertFalse(via['historico_nomes'])
        for termo, fim in [('Rua Sebastião Godoy Zezé Romano', 742),
                           ('Rua Felicidade Estrela de Godoy, Zezé Romano', 740)]:
            via, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(via['cep_publicado'], f'75652-{fim}')
        for termo in ('Rua CP-12 Zezé Romano', 'Zezé Romano 75652-744',
                      'Rua Sebastião Godoy, Zezé Romano, 75652-750'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])

    def test_cordeiro_ii_preserva_os_tres_ceps_e_a_cp12_de_cristina_park(self):
        for termo in ('Cordeiro II', 'Setor Cordeiro 2', 'Cordeiro 2', 'Setor Cordeiro II'):
            vias = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, {'75652-740', '75652-742', '75652-744'})
        vias = self.ler_json('/api/consulta', q='Rua CP-12')['resultados']
        self.assertEqual({v['cep_publicado'] for v in vias}, {'75652-733', '75652-744'})
        via, = self.ler_json('/api/consulta', q='CP12, Cordeiro II')['resultados']
        self.assertEqual(via['cep_publicado'], '75652-744')
        self.assertTrue(any(f.get('pdf_camara_assinado') and f['pagina'] == 3
                            for f in via['fontes_de_trecho']))

    def test_dona_ondina_preserva_divisas_e_grafias_do_ibge(self):
        for bairro in ('Dona Ondina', 'Residencial Dona Ondina'):
            vias = self.ler_json('/api/consulta', q=bairro)['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, {f'75652-{n}' for n in range(750, 770, 2)})
        for nome, fim, vizinho in [('Coronel Bento', 758, 734), ('Sebastião', 750, 738)]:
            vias = self.ler_json('/api/consulta', q=f'Rua {nome} de Godoy')['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, {f'75652-{n}' for n in (fim, vizinho)})
            via, = self.ler_json('/api/consulta', q=f'Rua {nome} de Godoy, Dona Ondina')['resultados']
            postal, = self.ler_json('/api/consulta', q=f'75652-{fim}')['resultados']
            self.assertEqual(via['trecho_id'], postal['trecho_id'])
            self.assertEqual(via['nome_postal_publicado'], f'Rua {nome} Godoy')
            self.assertFalse(via['historico_nomes'])
        vias = self.ler_json('/api/consulta', q='Avenida Antônio Alves Rabelo')['resultados']
        self.assertEqual({v['cep_publicado'] for v in vias}, {'75652-154', '75652-186', '75652-762'})

    def test_ruas_rdo_sem_transferir_o_bairro_do_censo(self):
        for numero, fim in enumerate((752, 754, 756, 760, 764, 768, 766), 1):
            via, = self.ler_json('/api/consulta', q=f'RDO-0{numero} Dona Ondina')['resultados']
            self.assertEqual(via['cep_publicado'], f'75652-{fim}')
            self.assertTrue(via['nota_trecho'])
            self.assertTrue(any('0127' in f['titulo'] for f in via['fontes_de_trecho']))
        for termo in ('RDO2, Cristina Park', 'RDO6, Cristina Park', 'RDO 7, Dona Ondina, 75652-768'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])

    def test_ruas_e_vielas_do_monte_verde_na_mesma_ficha(self):
        finais = {3: 392, 4: 400, 5: 402, 6: 406, 7: 410, 8: 412, 9: 418, 10: 422,
                  11: 426, 12: 428, 13: 432, 15: 430, 16: 424, 17: 420, 18: 414, 20: 404}
        for numero, fim in finais.items():
            with self.subTest(numero=numero):
                rua, = self.ler_json('/api/consulta', q=f'R. MV{numero:02} Monte Verde')['resultados']
                viela, = self.ler_json('/api/consulta', q=f'Viela MV-{numero}, Conjunto Habitacional Monte Verde')['resultados']
                self.assertEqual(rua['trecho_id'], viela['trecho_id'])
                self.assertEqual(rua['cep_publicado'], f'75652-{fim}')
                self.assertEqual(rua['nome_postal_publicado'], f'Viela MV-{numero}')
                self.assertFalse(rua['historico_nomes'])
                self.assertEqual(rua['nomes_historicos'][0]['fonte_id'], 'planta-morrinhos-2025')

    def test_monte_verde_preserva_homonimos_e_limites_incertos(self):
        for nome in ('Monte Verde', 'Residencial Monte Verde', 'Setor Monte Verde'):
            vias = [via for pagina in (1, 2)
                    for via in self.ler_json('/api/consulta', q=nome, pagina=pagina)['resultados']]
            self.assertEqual(len({v['cep_publicado'] for v in vias if v['cep_publicado']}), 25)
            self.assertTrue(any(v['nome_municipal_documentado'] == 'Praça de Esportes Professor Paulo Antônio de Lima'
                                for v in vias))
        for termo, finais in [('Rua MV-3', {392, 374}), ('Rua MV-14', {436, 680}), ('Rua CP-3A', {438, 682}),
                              ('MV-1A', {434}), ('Viela MV-21', {416}), ('Rua MV-18', {414})]:
            vias = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, {f'75652-{fim}' for fim in finais})
        for termo in ('Rua MV-3, Monte Verde, 75652-374', 'Rua MV-4, Setor Aeroporto II'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])

    def test_acessos_do_jardim_portugal_na_lei_1467(self):
        for termo in ('Rua Carmindo Coelho G de Almeida', 'Rua Carmindo Coelho Gouveia de Almeida'):
            via, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(via['cep_publicado'], '75652-466')
            lei, = via['historico_nomes']
            self.assertEqual(lei['artigo'], '2º, alínea “a”')
            self.assertTrue(lei['pdf_camara_assinado'])
            self.assertTrue(lei['ficha_prefeitura'].endswith('id=2427'))
        eurico, = self.ler_json('/api/consulta', q='75652-467')['resultados']
        self.assertFalse(eurico['historico_nomes'])
        self.assertIn('FC-5', eurico['nota_trecho'])
        self.assertTrue(eurico['fontes_de_trecho'][0]['pdf_camara_assinado'])

    def test_ruas_jc_por_numero_e_nome_do_condominio(self):
        bairro = 'Condomínio Recanto das Araras'
        for nome in (bairro, 'Recanto das Araras', 'Cond. Recanto das Araras'):
            vias = self.ler_json('/api/consulta', q=nome)['resultados']
            self.assertEqual({v['cep_publicado'] for v in vias}, {f'75650-{i}' for i in range(430, 443, 2)})
            self.assertEqual({v['bairro'] for v in vias}, {bairro})
        pares = [('I', '430'), ('II', '436'), ('III', '438'), ('IV', '440'), ('V', '432'), ('VI', '434')]
        for numero, (romano, fim) in enumerate(pares, 1):
            for consulta in (f'Rua JC-{romano}', f'JC{romano}', f'Rua JC {numero}', f'JC{numero} Recanto das Araras',
                             f'R. JC-0{numero}, Cond. Recanto das Araras'):
                ficha, = self.ler_json('/api/consulta', q=consulta)['resultados']
                self.assertEqual(ficha['cep_publicado'], '75650-' + fim)
                self.assertEqual(ficha['nome_postal_publicado'], 'Rua JC-' + romano)
                self.assertFalse(ficha['historico_nomes'])
                self.assertIn('quadras', ficha['nota_trecho'])
        for termo in ('Rua JC 7', 'Rua JC-VII', 'Rua 1, Recanto das Araras', 'Rua JC2, JK', 'JC1 75650-440'):
            self.assertFalse(self.ler_json('/api/consulta', q=termo)['resultados'])

    def test_recanto_das_araras_nao_herda_lei_do_morro_da_saudade(self):
        via, = self.ler_json('/api/consulta', q='Adelino Ribeiro, Recanto das Araras')['resultados']
        self.assertEqual(via['cep_publicado'], '75650-442')
        self.assertFalse(via['historico_nomes'])
        self.assertIn('75650-500', via['nota_trecho'])
        mapas = [f['url'] for f in via['fontes_de_trecho'] if f['url'].startswith('/fontes/mapas/')]
        self.assertEqual(len(mapas), 2)
        for url in mapas:
            with urlopen(self.url + url, timeout=5) as pdf:
                self.assertEqual(pdf.read(5), b'%PDF-')
        morro, = self.ler_json('/api/consulta', q='75650-534')['resultados']
        self.assertEqual(morro['historico_nomes'][0]['numero'], '1.357')

    def test_barra_do_cordeiro_por_nome_do_setor_e_do_loteamento(self):
        ceps = {'75650-' + str(i) for i in [380, 381, 382, 384, 386, 388, 390, 392, 394, 396, 398, 400]}
        for nome in ('Barra do Cordeiro', 'Luiz Falone', 'Setor Luiz Falone', 'Loteamento Zacarias'):
            vias = self.ler_json('/api/consulta', q=nome)['resultados']
            self.assertEqual(len(vias), 12)
            self.assertEqual({v['cep_publicado'] for v in vias}, ceps)
            self.assertEqual({v['bairro'] for v in vias}, {'Barra do Cordeiro'})
            for v in vias:
                self.assertTrue(any(f.get('pdf_prefeitura_assinado') and f['ficha_prefeitura'].endswith('=298')
                                    for f in v['fontes_de_trecho']))
                self.assertFalse(v['historico_nomes'])
        for termo, fim in [('Rua 7 Zacarias', '394'), ('Rua 9, Luiz Falone', '390'), ('Rua 10 Setor Luiz Falone', '392')]:
            via, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(via['cep_publicado'], '75650-' + fim)
            self.assertTrue(any(f.get('ficha_prefeitura', '').endswith('=1266') for f in via['fontes_de_trecho']))
        for termo, bairro in [('Zacarias', 'Setor Cordeiro'), ('Rua 7, Luiz Falone', 'Jardim América')]:
            self.assertFalse(self.ler_json('/api/consulta', q=termo, bairro=bairro)['resultados'])

    def test_boiadeira_preserva_os_dois_ceps_e_fontes(self):
        for nome in ('Rua Boiadeira', 'Rua do Boiadeiro'):
            vias = self.ler_json('/api/consulta', q=nome)['resultados']
            self.assertEqual({(v['bairro'], v['cep_publicado']) for v in vias},
                             {('Barra do Cordeiro', '75650-380'), ('JK', '75650-422')})
        ficha, = self.ler_json('/api/consulta', q='Rua Boiadeira, Zacarias')['resultados']
        self.assertEqual(ficha['cep_publicado'], '75650-380')
        self.assertIn('por face', ficha['nota_trecho'])
        mapa, = [f['url'] for f in ficha['fontes_de_trecho'] if f['url'].startswith('/fontes/mapas/')]
        with urlopen(self.url + mapa, timeout=5) as pdf:
            self.assertEqual(pdf.read(5), b'%PDF-')

    def test_domingos_ricardo_na_rua_4_por_bairro(self):
        for bairro, fim, setor in [('Jardim América', '278', '0018'), ('São Francisco de Assis', '205', '0041')]:
            for termo in ['Rua 4', 'Rua Quatro', 'Rua Domingos Ricardo de Souza']:
                ficha, = self.ler_json('/api/consulta', q=termo, bairro=bairro)['resultados']
                self.assertEqual(ficha['cep_publicado'], '75650-' + fim)
                uso, = ficha['nomes_historicos']
                self.assertEqual((uso['nome'], uso['ano']), ('Rua 4', 2010))
                self.assertEqual(uso['url'], '/fontes/mapas/52138060500' + setor + '.pdf')
                self.assertFalse(ficha['historico_nomes'])
            with urlopen(self.url + uso['url'], timeout=5) as pdf:
                self.assertEqual(pdf.read(5), b'%PDF-')

    def test_variantes_da_planta_em_sao_francisco_sem_criar_ato(self):
        for termo, fim in [('Rua 24-A', '197'), ('Rua 24 de Outubro', '196'), ('Rua Camponeza', '178'),
                           ('Rua Independência', '182'), ('Rua Belo Horizonte', '192')]:
            fichas = self.ler_json('/api/consulta', q=termo, bairro='São Francisco de Assis')['resultados']
            postal, = [f for f in fichas if f['cep_publicado']]
            self.assertEqual(postal['cep_publicado'], '75650-' + fim)
            self.assertEqual(postal['nomes_historicos'][0]['tipo_fonte'], 'planta municipal')
            self.assertFalse(postal['historico_nomes'])
            if fim == '192':
                self.assertIn('64/1961', postal['nota_trecho'])
                self.assertTrue(any(not f['cep_publicado'] for f in fichas))

    def test_rua_27_e_homonimos_do_jardim_america(self):
        via, = self.ler_json('/api/consulta', q='75650-170')['resultados']
        self.assertEqual({f['ficha_prefeitura'].split('=')[-1] for f in via['fontes_de_trecho']
                          if f.get('pdf_prefeitura_assinado')}, {'114', '714'})
        for fim, outro in [('293', '358'), ('310', '340')]:
            ficha, = self.ler_json('/api/consulta', q='75650-' + fim)['resultados']
            self.assertEqual(ficha['bairro'], 'Jardim América')
            self.assertIn('75650-' + outro, ficha['nota_trecho'])
            self.assertFalse(ficha['historico_nomes'])

    def test_avenida_h_identifica_tenente_santana_sem_unificar_ceps(self):
        por_nome = self.ler_json('/api/consulta', q='Avenida H')['resultados']
        self.assertEqual({v['cep_publicado'] for v in por_nome if 'Tenente Santana' in v['nome_postal_publicado']},
                         {'75654-226', '75654-328'})
        for bairro, cep in [('Vila Santos Dumont', '75654-226'), ('Vila Santos Dumont II', '75654-328')]:
            atual, = self.ler_json('/api/consulta', q='Avenida Tenente Santana', bairro=bairro)['resultados']
            anterior, = self.ler_json('/api/consulta', q='Avenida H', bairro=bairro)['resultados']
            self.assertEqual(atual['trecho_id'], anterior['trecho_id'])
            self.assertEqual(atual['cep_publicado'], cep)
            ato, = atual['historico_nomes']
            self.assertEqual((ato['numero'], ato['nome_anterior'], ato['data_publicacao']),
                             ('3.851', 'Avenida H', '2023-03-02'))
            self.assertIn('2ª Etapa', ato['bairro_no_ato'])
            self.assertIn('75654-226' if cep.endswith('328') else '75654-328', atual['nota_trecho'])

    def test_santos_dumont_preserva_os_codigos_e_as_passagens_sem_nome(self):
        for fim, pista in [('244', 'passagem'), ('272', 'via sem nome'), ('324', 'delimitar'),
                           ('218', '75654-348'), ('348', 'Avenida B'), ('252', '3.389'),
                           ('336', 'Rua 213')]:
            via, = self.ler_json('/api/consulta', q='75654-' + fim)['resultados']
            self.assertIn(pista, via['nota_trecho'])
            self.assertTrue(via['fontes_de_trecho'])
            self.assertFalse(via['historico_nomes'])

    def test_vilas_preservam_homonimos_e_trechos_a_localizar(self):
        for termo, fim in [('Rua 2', '002'), ('Rua 3', '010'), ('Rua P', '014')]:
            via, = self.ler_json('/api/consulta', q=termo, bairro='Vila Bela')['resultados']
            self.assertEqual(via['cep_publicado'], '75654-' + fim)
            self.assertIn('Falta uma planta', via['nota_trecho'])
            self.assertFalse(via['historico_nomes'])
        for termo, fim in [('Rua 1', '004'), ('Rua I', '036'), ('Rua L', '022'), ('Rua 24', '020')]:
            via, = self.ler_json('/api/consulta', q=termo, bairro='Vila Bela')['resultados']
            self.assertEqual(via['cep_publicado'], '75654-' + fim)
            self.assertTrue(via['fontes_de_trecho'])
        nunes, = self.ler_json('/api/consulta', q='Rua 02', bairro='Vila Nunes')['resultados']
        self.assertEqual(nunes['cep_publicado'], '75650-006')
        self.assertIn('quadra 22', nunes['nota_trecho'])
        self.assertTrue(nunes['fontes_de_trecho'][0]['pdf_camara_assinado'])
        self.assertFalse(nunes['historico_nomes'])

    def test_aeroporto_preserva_limites_e_praca_da_segunda_etapa(self):
        for q, cep, pista in [('Rua 19', '75654-056', '75654-150'),
                              ('Rua 214-A', '75654-089', '117,15 m'),
                              ('Rua 216', '75654-123', 'quadra 77')]:
            with self.subTest(q=q):
                via, = self.ler_json('/api/consulta', q=q, bairro='Setor Aeroporto')['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                self.assertIn(pista, via['nota_trecho'])
                self.assertTrue(via['fontes_de_trecho'])
                self.assertFalse(via['historico_nomes'])
        praca, = self.ler_json('/api/consulta', q='Carmo Pereira Arantes')['resultados']
        self.assertIsNone(praca['cep_publicado'])
        lei, = praca['historico_nomes']
        self.assertTrue(lei['pdf_camara_assinado'])
        self.assertEqual(lei['data_publicacao'], '2007-08-30')
        self.assertIn('Carmo-Pereira-Arantes.pdf', lei['ficha_prefeitura'])
        self.assertTrue(lei['ficha_camara'].endswith('/2974/lei-2360-2020'))
        self.assertEqual({(r['tipo'], r['cep']) for r in praca['referencias_vias']},
                         {('entorno', '75654-350'), ('entorno', '75654-332'), ('entorno', '75654-336')})
        for cep in ('75654-350', '75654-332', '75654-336'):
            resultado, = self.ler_json('/api/consulta', q=cep)['resultados']
            self.assertEqual(resultado['bairro'], 'Vila Santos Dumont II')
            self.assertNotEqual(praca['trecho_id'], resultado['trecho_id'])

    def test_aeroporto_preserva_as_transversais_das_ruas_206_a_208(self):
        ids = set()
        for termo, cep, ponto in [
            ('Rua 206', '75654-116', 'rotatória'),
            ('Rua 207', '75654-124', '71 e 58'),
            ('Rua 208', '75654-118', '0070 e 0071'),
            ('Rua 209', '75654-130', '75654-190'),
            ('Rua 211', '75654-126', '80 e 81'),
            ('Rua C 1', '75654-128', 'quadra 80'),
            ('Rua 212', '75654-086', 'quadra 73'),
            ('Rua 212-A', '75654-094', '208 à 203'),
            ('Rua 212 B', '75654-122', 'outra posição'),
        ]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo, bairro='Setor Aeroporto')['resultados']
                ids.add(via['trecho_id'])
                self.assertEqual(via['cep_publicado'], cep)
                self.assertIn(ponto, via['nota_trecho'])
                self.assertTrue(via['fontes_de_trecho'])
                self.assertEqual(via['historico_nomes'], [])
                if cep == '75654-086':
                    self.assertTrue(any('Avenida 212' in f['nota'] for f in via['fontes_de_trecho']))
        self.assertEqual(len(ids), 9)
        for termo, cep in [('Rua 209', '75654-190'), ('Rua 212', '75654-192')]:
            outra, = self.ler_json('/api/consulta', q=termo, bairro='Vila Santos Dumont')['resultados']
            self.assertEqual(outra['cep_publicado'], cep)
            self.assertNotIn(outra['trecho_id'], ids)

    def test_aeroporto_separa_204_204a_204b_e_205(self):
        ids = set()
        for termo, cep, ponto in [
            ('Rua 204', '75654-112', '210 e 212'),
            ('Rua 204-A', '75654-098', 'quadra municipal 66'),
            ('Rua 204 B', '75654-106', 'Falta confirmar'),
            ('Rua 205', '75654-114', 'cruza a 214'),
        ]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo, bairro='Setor Aeroporto')['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                ids.add(via['trecho_id'])
                self.assertIn(ponto, via['nota_trecho'])
                self.assertTrue(via['fontes_de_trecho'])
                self.assertEqual(via['historico_nomes'], [])
                if cep == '75654-098':
                    self.assertTrue(any(f.get('ficha_camara', '').endswith('/1040/lei-1980-2003')
                                        for f in via['fontes_de_trecho']))
        self.assertEqual(len(ids), 4)
        vizinha, = self.ler_json('/api/consulta', q='Rua 204A', bairro='Setor Aeroporto III')['resultados']
        self.assertEqual(vizinha['cep_publicado'], '75654-148')
        self.assertNotIn(vizinha['trecho_id'], ids)
        self.assertNotIn('quadra municipal 66', vizinha.get('nota_trecho', ''))

    def test_aeroporto_preserva_os_sufixos_de_202a_e_203a(self):
        ids = set()
        for termo, cep, ponto in [
            ('Rua 202-A', '75654-080', 'quadra 27'),
            ('Rua 203', '75654-092', 'Rua 213'),
            ('Rua 203 A', '75654-088', 'Rua 17'),
        ]:
            with self.subTest(termo=termo):
                via, = self.ler_json('/api/consulta', q=termo, bairro='Setor Aeroporto')['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                ids.add(via['trecho_id'])
                self.assertIn(ponto, via['nota_trecho'])
                self.assertTrue(via['fontes_de_trecho'])
                self.assertEqual(via['historico_nomes'], [])
        self.assertEqual(len(ids), 3)
        antiga, = self.ler_json('/api/consulta', q='Rua 202', bairro='Setor Aeroporto')['resultados']
        self.assertEqual(antiga['cep_publicado'], '75654-084')
        self.assertNotIn(antiga['trecho_id'], ids)

    def test_aeroporto_distingue_as_ruas_1_e_22_e_suas_vizinhas(self):
        ids = set()
        for cep, termo, referencia in [
            ('75654-060', 'Rua 1', 'Viela 1'),
            ('75654-074', 'Rua 01-A', 'ruas 19 e 20'),
            ('75654-079', 'Rua 22A', '75656-216'),
            ('75654-078', 'Rua 22 B', 'Rua 203A'),
            ('75654-081', 'Rua 22', 'quadras municipais 24 e 68'),
            ('75654-058', 'Rua Evangelista Valério Cardoso', '75654-081'),
        ]:
            with self.subTest(cep=cep):
                via, = self.ler_json('/api/consulta', q=termo, bairro='Setor Aeroporto')['resultados']
                self.assertEqual(via['cep_publicado'], cep)
                ids.add(via['trecho_id'])
                self.assertIn(referencia, via['nota_trecho'])
                self.assertTrue(via['fontes_de_trecho'])
                self.assertEqual(via['historico_nomes'], [])
                if cep == '75654-058':
                    self.assertIn('Rua Agenor Vicente da Silva', via['variantes_postais'])
        self.assertEqual(len(ids), 6)
        for termo in ('Rua 22, Setor Aeroporto', 'R. vinte e dois, Setor Aeroporto'):
            exata, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(exata['cep_publicado'], '75654-081')
        conflito = self.ler_json('/api/consulta', q='Rua 22, CEP 75654-079')
        self.assertEqual(conflito['resultados'], [])
        anterior, = self.ler_json('/api/consulta', q='Rua Agenor Vicente da Silva',
                                  bairro='Setor Aeroporto')['resultados']
        self.assertEqual(anterior['cep_publicado'], '75654-058')
        vila, = self.ler_json('/api/consulta', q='Rua 22-A', bairro='Vila Nossa Senhora do Carmo')['resultados']
        self.assertEqual(vila['cep_publicado'], '75656-216')
        self.assertNotIn(vila['trecho_id'], ids)

    def test_ruas_18a_20a_e_21a_do_oeste_preservam_o_sufixo(self):
        for numero, cep, vizinha, referencia in [
            ('18', '75650-044', '75650-046', 'antiga Rua 17'),
            ('20', '75650-052', '75650-058', 'Rua Pernambuco'),
            ('21', '75650-056', '75650-048', 'antiga Rua 22'),
        ]:
            with self.subTest(numero=numero):
                ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
                self.assertIn(referencia, ficha['nota_trecho'])
                self.assertEqual(ficha['historico_nomes'], [])
                for sufixo in ('A', '-A', ' A'):
                    via, = self.ler_json('/api/consulta', q='Rua ' + numero + sufixo,
                                         bairro='Setor Oeste')['resultados']
                    self.assertEqual(via['trecho_id'], ficha['trecho_id'])
                outra, = self.ler_json('/api/consulta', q=vizinha)['resultados']
                self.assertNotEqual(outra['trecho_id'], ficha['trecho_id'])
                encontradas = self.ler_json('/api/consulta', q='Rua ' + numero,
                                            bairro='Setor Oeste')['resultados']
                self.assertEqual([v['trecho_id'] for v in encontradas], [outra['trecho_id']])

    def test_ruas_16_e_16a_do_oeste_mantem_ceps_e_limites_separados(self):
        ids = set()
        for cep, termos, ressalva in [
            ('75650-036', ('Rua 16A', 'Rua 16-A', 'Rua 16 A'), 'falta localizar a Rua 16A'),
            ('75650-038', ('Rua 16', 'Rua Dezesseis'), 'dois braços do traçado em L'),
        ]:
            ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
            ids.add(ficha['trecho_id'])
            self.assertEqual(ficha['bairro'], 'Setor Oeste')
            self.assertIn(ressalva, ficha['nota_trecho'])
            self.assertEqual(ficha['historico_nomes'], [])
            for termo in termos:
                resultado, = self.ler_json('/api/consulta', q=termo, bairro='Setor Oeste')['resultados']
                self.assertEqual(resultado['trecho_id'], ficha['trecho_id'])
        self.assertEqual(len(ids), 2)

    def test_rua_25_do_oeste_termina_na_rua_14_e_nao_herda_avenida_25(self):
        ids = set()
        for bairro, cep, limite in [('Setor Oeste', '75650-020', 'termina na Rua 14'),
                                    ('Centro', '75650-156', 'acompanha o Cemitério São Miguel')]:
            ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
            ids.add(ficha['trecho_id'])
            self.assertEqual(ficha['bairro'], bairro)
            self.assertIn(limite, ficha['nota_trecho'])
            self.assertEqual(ficha['historico_nomes'], [])
            for termo in ('Rua 25', 'Rua Vinte e Cinco'):
                por_nome, = self.ler_json('/api/consulta', q=termo, bairro=bairro)['resultados']
                self.assertEqual(por_nome['trecho_id'], ficha['trecho_id'])
        self.assertEqual(len(ids), 2)
        self.assertEqual(self.ler_json('/api/consulta', q='Avenida 25', bairro='Setor Oeste')['resultados'], [])
        centro, = self.ler_json('/api/consulta', q='Avenida 25')['resultados']
        self.assertEqual(centro['cep_publicado'], '75650-156')

    def test_rua_para_nao_herda_nome_do_predio_do_antigo_forum(self):
        ficha, = self.ler_json('/api/consulta', q='75650-116')['resultados']
        for nome in ('Rua Pará', 'Rua Para'):
            resultado, = self.ler_json('/api/consulta', q=nome, bairro='Centro')['resultados']
            self.assertEqual(resultado['trecho_id'], ficha['trecho_id'])
        self.assertEqual(ficha['historico_nomes'], [])
        self.assertEqual(ficha['nome_postal_publicado'], 'Rua Pará')
        for limite in ('Doutor Gumercindo Otero', 'Dom Pedro II', 'Coronel Pedro Nunes'):
            self.assertIn(limite, ficha['nota_trecho'])
        leis = [f for f in ficha['fontes_de_trecho'] if f.get('pdf_prefeitura_assinado')]
        self.assertEqual({f['titulo'] for f in leis}, {'Lei nº 1.425/1996, art. 1º', 'Lei nº 2.023/2003, art. 1º'})

    def test_tiradentes_separa_limites_da_via_e_trecho_do_edital(self):
        ficha, = self.ler_json('/api/consulta', q='75650-108')['resultados']
        por_nome, = self.ler_json('/api/consulta', q='Rua Tiradentes', bairro='Centro')['resultados']
        self.assertEqual(ficha['trecho_id'], por_nome['trecho_id'])
        self.assertEqual(ficha['historico_nomes'], [])
        for nome in ('Gumercindo Otero', 'Evaristo Frauzino', '7 de Setembro', 'Maestro Vicente José Vieira'):
            self.assertIn(nome, ficha['nota_trecho'])
        fontes = ficha['fontes_de_trecho']
        lei, = [f for f in fontes if f.get('pdf_prefeitura_assinado')]
        self.assertIn('1.894/2002', lei['titulo'])
        self.assertTrue(any(f.get('pagina') == 29 and '123 m' in f['nota'] for f in fontes))

    def test_rua_quatro_do_centro_preserva_curva_e_separa_homonimos(self):
        ficha, = self.ler_json('/api/consulta', q='75650-106')['resultados']
        self.assertEqual((ficha['nome_postal_publicado'], ficha['bairro']), ('Rua 4', 'Centro'))
        for termo in ('Rua Quatro', 'Rua 4', 'Rua 04'):
            resultado, = self.ler_json('/api/consulta', q=termo, bairro='Centro')['resultados']
            self.assertEqual(resultado['trecho_id'], ficha['trecho_id'])
        self.assertEqual(ficha['historico_nomes'], [])
        for limite in ('Rua Goiás', 'Rua 2', 'Rua Sergipe'):
            self.assertIn(limite, ficha['nota_trecho'])
        for cep in ('75650-735', '75650-164', '75656-128'):
            outra, = self.ler_json('/api/consulta', q=cep)['resultados']
            self.assertNotEqual(outra['trecho_id'], ficha['trecho_id'])
            self.assertTrue(outra['historico_nomes'])

    def test_rua_2_mantem_tres_trechos_sem_herdar_a_lei_da_rua_4(self):
        ids = set()
        for bairro, cep, limite in [('Centro', '75650-104', 'Rua Quatro e a Rua Sergipe'),
                                    ('Vila Santa Rosa', '75650-733', 'Rua Sergipe e a Rua 5'),
                                    ('Jardim Venezuela', '75650-162', 'depois da Rua 1')]:
            ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
            ids.add(ficha['trecho_id'])
            self.assertEqual((ficha['nome_postal_publicado'], ficha['bairro']), ('Rua 2', bairro))
            self.assertIn(limite, ficha['nota_trecho'])
            self.assertEqual(ficha['historico_nomes'], [])
            for termo in ('Rua 2', 'Rua 02', 'Rua Dois'):
                resultado, = self.ler_json('/api/consulta', q=termo, bairro=bairro)['resultados']
                self.assertEqual(resultado['trecho_id'], ficha['trecho_id'])
            if bairro == 'Centro':
                fontes = ficha['fontes_de_trecho']
                self.assertTrue(any(f.get('pdf_camara_assinado') for f in fontes))
                self.assertTrue(any(f.get('pdf_prefeitura_assinado') for f in fontes))
        self.assertEqual(len(ids), 3)

    def test_mato_grosso_no_centro_preserva_nome_e_distingue_limite_da_obra(self):
        ids = set()
        for termo in ('Rua Mato Grosso', 'R. Mato Grosso, Centro', '75650-092'):
            ficha, = self.ler_json('/api/consulta', q=termo)['resultados']
            ids.add(ficha['trecho_id'])
            self.assertEqual((ficha['nome_postal_publicado'], ficha['bairro'], ficha['cep_publicado']),
                             ('Rua Mato Grosso', 'Centro', '75650-092'))
            self.assertEqual(ficha['historico_nomes'], [])
            self.assertEqual(ficha['nomes_historicos'], [])
            self.assertIn('Gumercindo Otero até a Rua Goiás', ficha['nota_trecho'])
            self.assertIn('Coronel Pedro Nunes', ficha['nota_trecho'])
            fontes = ficha['fontes_de_trecho']
            for setor in ('0011', '0118'):
                self.assertTrue(any(f['url'].endswith(f'd_52138060500{setor}.pdf') for f in fontes))
            memorial, = [f for f in fontes if 'Microrevestimento' in f['url']]
            self.assertEqual(memorial['pagina'], 12)
        self.assertEqual(len(ids), 1)

    def test_couto_magalhaes_variantes_fiscais_sem_renomeacao(self):
        ids = set()
        for termo in ('Rua Couto Magalhães', 'Av. Couto Magalhães', 'Avenida Couto de Magalhães', '75650-086'):
            ficha, = self.ler_json('/api/consulta', q=termo)['resultados']
            ids.add(ficha['trecho_id'])
            self.assertEqual((ficha['nome_postal_publicado'], ficha['bairro'], ficha['cep_publicado']),
                             ('Avenida Couto de Magalhães', 'Centro', '75650-086'))
            self.assertEqual(ficha['historico_nomes'], [])
            self.assertEqual([(h['ano'], h['pagina']) for h in ficha['nomes_historicos']],
                             [(2005, 3), (2013, 3), (2017, 158)])
            self.assertIn('Rua Ceará à Rua Rio de Janeiro', ficha['nota_trecho'])
            colegio, = [f for f in ficha['fontes_de_trecho'] if '4.350/2026' in f['titulo']]
            self.assertTrue(colegio['pdf_prefeitura_assinado'])
        self.assertEqual(len(ids), 1)
        self.assertFalse(self.ler_json('/api/consulta', q='Rua Couto Magalhães', bairro='JK')['resultados'])

    def test_major_limirio_e_alagoas_preservam_bairro_e_cep(self):
        for cep, bairro, texto in [('75650-128', 'Centro', '22 faces'),
                                    ('75650-136', 'Centro', 'divisão postal'),
                                    ('75650-414', 'JK', 'divisão postal')]:
            with self.subTest(cep=cep):
                ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
                self.assertEqual((ficha['bairro'], ficha['cep_publicado']), (bairro, cep))
                self.assertIn(texto, ficha['nota_trecho'])
                self.assertFalse(ficha['historico_nomes'])
                self.assertTrue(any(f.get('pdf_prefeitura_assinado') for f in ficha['fontes_de_trecho']))
        morro, = self.ler_json('/api/consulta', q='75650-558')['resultados']
        self.assertNotIn('divisão postal', morro.get('nota_trecho', ''))

    def test_sao_paulo_separa_indicio_historico_de_endereco_postal(self):
        antiga = self.ler_json('/api/consulta', q='Rua de Sao Paulo')
        self.assertEqual(antiga['total'], 0)
        nota, = antiga['referencias_historicas']
        self.assertEqual((nota['ano'], nota['fontes'][0]['pagina']), (1896, 50))
        self.assertNotIn('cep_publicado', nota)
        for q in (nota['consulta_relacionada'], '75650-132'):
            atual, = self.ler_json('/api/consulta', q=q)['resultados']
            self.assertEqual((atual['cep_publicado'], atual['bairro']), ('75650-132', 'Centro'))
            self.assertFalse(atual['nomes_historicos'])
            self.assertFalse(atual['historico_nomes'])
            self.assertIn('Rio de Janeiro', atual['nota_trecho'])
            self.assertIn('Avenida A', atual['nota_trecho'])
            self.assertIn('CEP do trecho no JK', atual['nota_trecho'])
            clinica, = [f for f in atual['fontes_de_trecho'] if 'CNES 0281069' in f['titulo']]
            self.assertIn('antes da Rio de Janeiro', clinica['nota'])
            self.assertIn('007/004', clinica['nota'])
            obra, = [f for f in atual['fontes_de_trecho'] if '1.013/1991' in f['titulo']]
            self.assertTrue(obra['pdf_camara_assinado'])
            self.assertEqual(obra['pagina'], 2)
            lei = atual['fontes_de_trecho'][0]
            self.assertTrue(lei['pdf_camara_assinado'])
            self.assertTrue(lei['ficha_prefeitura'].endswith('id=2222'))

    def test_rua_6_do_jk_nao_estende_o_cep_da_isolina_a_sao_paulo(self):
        ficha, = self.ler_json('/api/consulta', q='75650-410')['resultados']
        self.assertEqual(ficha['bairro'], 'JK')
        self.assertIn('03 e Alagoas', ficha['nota_trecho'])
        self.assertTrue(ficha['fontes_de_trecho'][0]['pdf_prefeitura_assinado'])
        for q in ('Rua São Paulo', 'Avenida A', 'Rua A'):
            dados = self.ler_json('/api/consulta', q=q, bairro='JK')
            self.assertFalse({'75650-410', '75650-132'} &
                             {r.get('cep_publicado') for r in dados['resultados']})

    def test_liberdade_e_rosario_separam_quadro_fiscal_de_memorias_da_praca(self):
        antigo = self.ler_json('/api/consulta', q='Largo da Liberdade')
        self.assertEqual(antigo['total'], 0)
        largo, = antigo['referencias_historicas']
        self.assertEqual((largo['ano'], largo['nome']), (1896, 'Largo da Liberdade'))
        self.assertNotIn('nome_correspondente', largo)
        for q in (largo['consulta_relacionada'], 'Largo do Rosario', 'Praça da Rodoviária', 'Praça Rui Barbosa'):
            dados = self.ler_json('/api/consulta', q=q)
            self.assertEqual(dados['resultados'], [])
            praca, = dados['referencias_historicas']
            self.assertIsNone(praca['ano'])
            self.assertEqual(praca['nome_correspondente'], 'Praça Rui Barbosa')
            self.assertTrue(any(f.get('pdf_prefeitura_assinado') for f in praca['fontes']))
            self.assertNotIn('cep_publicado', praca)
        for q in ('Rua da Liberdade', 'Largo da Liberdade, CEP 75650-132', 'Rua de São Paulo, Centro'):
            self.assertNotIn('referencias_historicas', self.ler_json('/api/consulta', q=q))

    def test_pesquisa_das_ruas_5_e_10_respeita_o_bairro_e_o_alcance_da_lei(self):
        for nome, cep, quantidade in [('Rua 5', '75650-112', 2), ('Rua 10', '75650-148', 3)]:
            for termo in (cep, nome + ', Centro'):
                ficha, = self.ler_json('/api/consulta', q=termo)['resultados']
                self.assertEqual(ficha['cep_publicado'], cep)
                self.assertEqual(ficha['nome_postal_publicado'], nome)
                self.assertEqual(ficha['situacao_historico'], 'historico_a_confirmar')
                self.assertFalse(ficha['historico_nomes'])
                self.assertFalse(ficha['nomes_historicos'])
                self.assertIn('IBGE', ficha['nota_trecho'])
                self.assertEqual(len(ficha['fontes_de_trecho']), quantidade)
        lei = ficha['fontes_de_trecho'][0]
        self.assertTrue(lei['pdf_prefeitura_assinado'])
        self.assertTrue(lei['ficha_prefeitura'].endswith('id=856'))
        self.assertTrue(lei['url'].endswith('8ee4299646c2f8859db232711247f6c2.pdf'))
        self.assertNotIn('arquivo', lei)
        for cep in ('75650-160', '75650-731', '75650-126', '75650-588'):
            for ficha in self.ler_json('/api/consulta', q=cep)['resultados']:
                self.assertNotIn('fontes_de_trecho', ficha)

    def test_variantes_das_passagens_e_de_manoel_de_freitas_por_bairro(self):
        for nome, cep in [('Rua Manuel de Freitas', '75650-166'), ('Rua M. de Freitas', '75650-166'),
                          ('Passagem para Pedestres', '75656-059'), ('Viela Passagem para Pedestres', '75656-059')]:
            with self.subTest(nome=nome):
                ficha, = self.ler_json('/api/consulta', q=nome)['resultados']
                self.assertEqual(ficha['cep_publicado'], cep)
                self.assertIn(nome, [n['nome'] for n in ficha['nomes_historicos']])
                self.assertFalse(ficha['historico_nomes'])
                if cep == '75650-166':
                    fonte = ficha['fontes_de_trecho'][0]
                    self.assertTrue(fonte['pdf_prefeitura_assinado'])
                    self.assertTrue(fonte['ficha_prefeitura'].endswith('id=111'))
        for cep, texto in [('75650-118', 'Coronel Pedro Nunes'), ('75650-102', 'ruas de acesso'),
                           ('75650-168', '75650-166')]:
            ficha, = self.ler_json('/api/consulta', q=cep)['resultados']
            self.assertIn(texto, ficha['nota_trecho'])
            self.assertTrue(ficha['fontes_de_trecho'])
            self.assertFalse(ficha['nomes_historicos'])
            self.assertFalse(ficha['historico_nomes'])

    def test_lei_da_via_nao_atribui_nome_antigo_ao_trecho(self):
        for nome, ceps in [
            ('Rua São Miguel', ['75650-076', '75656-186', '75650-202']),
            ('Rua Belo Horizonte', ['75650-082', '75656-192', '75650-216']),
            ('Rua Uberlândia', ['75650-150']),
        ]:
            for cep in ceps:
                ficha, lei = self.ler_json('/api/consulta', q=cep)['resultados']
                self.assertEqual(lei['cep_consultado'], cep)
                self.assertTrue(lei['pendencia_trecho'])
                self.assertFalse(lei['cep_publicado'])
                ato, = ficha['historico_da_via']
                self.assertEqual(ato['nome_anterior'], nome)
                self.assertTrue(ato['url'])
                self.assertNotIn('arquivo', ato)
                self.assertFalse(ficha['historico_nomes'])
        for cep in ['75650-270', '75650-276', '75650-016']:
            ficha = self.ler_json('/api/consulta', q=cep)['resultados'][0]
            self.assertFalse(ficha['historico_da_via'])
            self.assertEqual(ficha['cep_publicado'], cep)
            if cep == '75650-016':
                self.assertNotIn('nota_trecho', ficha)
            else:
                self.assertIn('IBGE', ficha['nota_trecho'])

    def test_referencias_do_centro_preservam_os_limites_das_tres_leis(self):
        for cep, trecho, ficha_id in [('75650-076', 'Paraná', '1986'),
                                       ('75650-082', 'Monte Castelo', '1575'),
                                       ('75650-150', 'Porto Alegre', '2222'),
                                       ('75650-276', 'quadra 21', '981')]:
            postal, lei = self.ler_json('/api/consulta', q=cep)['resultados']
            self.assertIn(trecho, postal['nota_trecho'])
            self.assertFalse(lei['cep_publicado'])
            fonte, = [f for f in postal['fontes_de_trecho']
                      if f.get('ficha_prefeitura', '').endswith('id=' + ficha_id)]
            self.assertNotIn('arquivo', fonte)
            self.assertEqual(bool(fonte.get('pdf_prefeitura_assinado')), cep == '75650-082')
        for termo, cep in [('Rua M. Quintino', '75650-150'), ('Avenida B, Jardim América', '75650-296')]:
            ficha, = self.ler_json('/api/consulta', q=termo)['resultados']
            self.assertEqual(ficha['cep_publicado'], cep)
        self.assertIn('quadra 21', ficha['nota_trecho'])

    def test_praca_sady_exibe_grafia_municipal_e_preserva_o_ato(self):
        ids = set()
        for nome in ('Sady Carnot', 'Praça Sady Carnot de Ávila', 'Praça Sady Carnt'):
            with self.subTest(nome=nome):
                dados = self.ler_json('/api/consulta', q=nome)
                self.assertNotEqual(dados['criterio'], 'aproximada')
                trecho, = dados['resultados']
                ids.add(trecho['trecho_id'])
                self.assertEqual(trecho['nome_exibicao'], 'Praça Sady Carnot de Ávila')
                ato, = trecho['historico_nomes']
                self.assertEqual(ato['nome_atribuido'], 'Praça Sady Carnt')
                self.assertIn('possível erro de digitação', ato['nota'])
                self.assertFalse(ato['pdf_prefeitura_assinado'])
                self.assertEqual(ato['url'], '/fontes/leis/lei-109-1973.pdf')
                fonte, = (item for item in trecho['nomes_historicos'] if item['fonte_id'] == 'lei-2061-2004-sady')
                self.assertTrue(fonte['pdf_prefeitura_assinado'])
                self.assertTrue(fonte['ficha_prefeitura'].endswith('/id=1711'))
                self.assertTrue(fonte['url'].endswith('/6c91c7488e3ed18c4593d89a7360f39e.pdf'))
        self.assertEqual(len(ids), 1)

    def test_fontes_legais_indicam_disponibilidade_de_exemplar_assinado(self):
        fontes = {fonte['id']: fonte for fonte in self.ler_json('/api/fontes')['fontes']}
        self.assertTrue(fontes['lei-2292-2007']['pdf_prefeitura_assinado'])
        self.assertFalse(fontes['lei-165-1974']['pdf_prefeitura_assinado'])
        self.assertEqual(fontes['lei-165-1974']['url'], '/fontes/leis/lei-165-1974.pdf')
        for lei in ('1295-1994', '1301-1994', '1871-2001', '2359-2007'):
            fonte = fontes[f'lei-{lei}']
            self.assertFalse(fonte['pdf_prefeitura_assinado'])
            self.assertTrue(fonte['pdf_camara_assinado'])
            self.assertTrue(fonte['url'].startswith('https://nucleoleg.s3.us-east-2.amazonaws.com/'))
            self.assertTrue(fonte['ficha_camara'].endswith(f'/lei-{lei}'))
            self.assertTrue(fonte['ficha_prefeitura'])

    def test_cep_municipal_divergente_aparece_so_como_referencia_da_ficha(self):
        dumont, = self.ler_json('/api/consulta', q='75654-350')['resultados']
        self.assertEqual(dumont['cep_publicado'], '75654-350')
        referencia, = dumont['ceps_municipais_divergentes']
        self.assertEqual((referencia['cep'], referencia['referencia'], referencia['pagina']),
                         ('75654-216', '2025-12-09', 22))
        self.assertEqual(referencia['url'],
                         'https://morrinhos.go.gov.br/wp-content/uploads/2025/12/Morrinhos-09_12_2025_Ordem-de-Bairro.pdf')
        self.assertEqual(self.ler_json('/api/consulta', q='75654-216')['resultados'], [])
        aeroporto, = self.ler_json('/api/consulta', q='75654-123')['resultados']
        self.assertEqual(aeroporto['ceps_municipais_divergentes'], [])

    def test_paginacao_preserva_contagem_total(self):
        primeira = self.ler_json('/api/consulta', q='Rua', pagina=1)
        segunda = self.ler_json('/api/consulta', q='Rua', pagina=2)
        self.assertEqual(primeira['total'], segunda['total'])
        self.assertGreater(primeira['total'], len(primeira['resultados']))
        self.assertNotEqual(primeira['resultados'][0]['trecho_id'], segunda['resultados'][0]['trecho_id'])

    def test_consultas_individuais_preservam_o_nome_retornado_e_as_listas_municipais(self):
        for cep, bairro, nome, nome_na_lista in (
            ('75654-120', 'Setor Aeroporto', 'Avenida 101', 'Avenida Jaime Vilela'),
            ('75654-206', 'Vila Santos Dumont', 'Avenida Janhyme Vilela', 'Avenida Jaime Vilela'),
            ('75654-066', 'Setor Aeroporto', 'Rua 215', 'Rua 215'),
            ('75654-370', 'Setor Arca de Noé', 'Avenida Presidente Getúlio Vargas', 'Avenida Jadir Machado da Silva'),
            ('75656-292', 'Jardim Colibri', 'Avenida Presidente Getúlio Vargas', 'Avenida Jadir Machado da Silva'),
            ('75656-392', 'Residencial Valéria Reis', 'Avenida Presidente Getúlio Vargas', 'Avenida Jadir Machado da Silva'),
            ('75650-295', 'Jardim América', 'Rua Fábio Tavares', 'Rua Fábio Tavares'),
            ('75650-424', 'JK', 'Rua João Pinto de Oliveira', 'Rua João Pinto de Oliveira'),
        ):
            with self.subTest(cep=cep):
                trecho, = self.ler_json('/api/consulta', q=cep)['resultados']
                self.assertEqual((trecho['bairro'], trecho['nome_postal_publicado']), (bairro, nome))
                self.assertTrue(trecho['nome_postal_nos_correios'])
                fontes = trecho['observacoes_postais']
                self.assertEqual(fontes[0]['nome_original'], nome)
                self.assertEqual(fontes[0]['referencia'], '2026-11-30')
                self.assertTrue(any(fonte['nome_original'] == nome_na_lista
                                    and fonte['referencia'] == '2025-12-09' for fonte in fontes))

    def test_filtros_de_pendencia_funcionam_sem_nome_e_com_bairro(self):
        sem_cep = self.ler_json('/api/consulta', pendencia_cep='sem_cep_atual', bairro='Povoado de Marcelânia')
        self.assertEqual(sem_cep['criterio'], 'pendencias')
        self.assertTrue(any(item['nome_municipal_documentado'] == 'Rua Dona Etelvina Rosa de Jesus'
                            and item['cep_publicado'] is None for item in sem_cep['resultados']))
        fila = self.ler_json('/api/consulta', pendencia_cep='cadastro_a_confirmar', bairro='Povoado de Marcelânia')
        self.assertEqual(fila['total'], sem_cep['total'])
        correios = self.ler_json('/api/consulta', q='Rua 213', bairro='Vila Santos Dumont',
                                  pendencia_cep='correios_a_conferir')
        trecho, = correios['resultados']
        self.assertEqual(trecho['cep_publicado'], '75654-212')
        self.assertEqual(trecho['conferencia_correios'], 'pendente')
        geral = self.ler_json('/api/consulta', q='75650-000', pendencia_cep='correios_a_conferir')
        self.assertEqual(geral['total'], 0)
        with self.assertRaises(HTTPError) as erro:
            self.ler_json('/api/consulta', pendencia_cep='invalido')
        erro.exception.close()
        self.assertEqual(erro.exception.code, 400)

    def test_api_distingue_sugestao_de_correspondencia_documentada(self):
        dados = self.ler_json('/api/consulta', q='Rua Juvercna', bairro='Jardim América')
        self.assertEqual(dados['criterio'], 'aproximada')
        self.assertTrue(any(trecho['cep_publicado'] == '75650-281' for trecho in dados['resultados']))

    def test_interface_e_fontes_sao_servidas_pelo_mesmo_host(self):
        with urlopen(self.url, timeout=5) as resposta:
            self.assertIn('Consulta de logradouros', resposta.read().decode('utf-8'))
            self.assertEqual(resposta.headers['X-Content-Type-Options'], 'nosniff')
        dados = self.ler_json('/api/fontes')
        self.assertTrue(any(fonte['id'] == 'lista-2025-12-bairro' for fonte in dados['fontes']))

    def test_bloqueia_hosts_externos_e_arquivos_do_acervo(self):
        for caminho, cabecalho, codigo in (('/', {'Host': 'outro.example'}, 403),
                                           ('/morrinhos.sqlite3', {}, 404),
                                           ('/api/consulta', {}, 400)):
            with self.subTest(caminho=caminho), self.assertRaises(HTTPError) as retorno:
                urlopen(Request(self.url + caminho, headers=cabecalho), timeout=5)
            self.assertEqual(retorno.exception.code, codigo)
            retorno.exception.close()

    def test_cadastro_local_preserva_publicacao_e_busca_nomes_e_ceps(self):
        trecho, = self.ler_json('/api/consulta', q='Rua 216', bairro='Vila Santos Dumont')['resultados']
        dados = {'trecho_id': trecho['trecho_id'], 'nome_anterior': 'Rua 216',
                 'nome_novo': 'Rua de Teste da Memória', 'vigencia_desde': '2026-11-20',
                 'situacao_cep': 'alterado', 'cep_anterior': '75654-350', 'cep_novo': '75659-987',
                 'fonte': 'Comunicado de teste'}
        requisicao = Request(self.url + '/api/mudancas', data=json.dumps(dados).encode(),
                             headers={'Content-Type': 'application/json', 'Origin': self.url})
        with self.assertRaises(HTTPError) as erro:
            urlopen(requisicao, timeout=5)
        self.assertEqual(erro.exception.code, 403)
        erro.exception.close()
        self.servidor.edicao = True
        self.addCleanup(setattr, self.servidor, 'edicao', False)
        for codigo in (201, 200):
            with urlopen(requisicao, timeout=5) as resposta:
                self.assertEqual(resposta.status, codigo)
        self.assertEqual(self.ler_json('/api/consulta', q='75659-987')['total'], 0)
        for busca in ('Rua de Teste da Memória', 'Rua 216', '75654-350'):
            encontrados = self.ler_json('/api/consulta', q=busca, bairro='Vila Santos Dumont')['resultados']
            atual, = [item for item in encontrados if item['trecho_id'] == trecho['trecho_id']]
            self.assertEqual(atual['cep_publicado'], '75654-350')
            self.assertEqual(atual['conferencia_correios'], 'confirmado')
            mudanca, = atual['mudancas_cadastradas']
            self.assertIsNone(mudanca['cep_novo'])
        anterior = {**dados, 'nome_anterior': 'Rua de Teste Antiga', 'nome_novo': 'Rua 216',
                    'vigencia_desde': '1980-01-01', 'situacao_cep': 'mantido', 'cep_novo': ''}
        cabecalhos = {'Content-Type': 'application/json', 'Origin': self.url}
        for cadastro, status in (({**anterior, 'vigencia_desde': '1980-02-31'}, 400), (anterior, 201)):
            tentativa = Request(self.url + '/api/mudancas', data=json.dumps(cadastro).encode(), headers=cabecalhos)
            if status == 400:
                with self.assertRaises(HTTPError) as erro:
                    urlopen(tentativa, timeout=5)
                self.assertEqual(erro.exception.code, status)
                erro.exception.close()
            else:
                with urlopen(tentativa, timeout=5) as resposta:
                    self.assertEqual(resposta.status, status)
        antigo, = self.ler_json('/api/consulta', q='Rua de Teste Antiga')['resultados']
        self.assertEqual([m['vigencia_desde'] for m in antigo['mudancas_cadastradas']], ['2026-11-20', '1980-01-01'])
        self.assertEqual(antigo['mudancas_cadastradas'][1]['cep_novo'], '75654-350')
        filtros = {'q': 'Rua 216', 'pendencia_cep': 'cadastro_a_confirmar', 'bairro': 'Vila Santos Dumont'}
        pendente = {**dados, 'nome_novo': 'Rua de Teste com CEP Pendente',
                    'situacao_cep': 'desconhecido', 'cep_novo': ''}
        resolvido = {**pendente, 'situacao_cep': 'alterado', 'cep_novo': '75659-987'}
        for cadastro, total in ((pendente, 1), (resolvido, 0)):
            tentativa = Request(self.url + '/api/mudancas', data=json.dumps(cadastro).encode(), headers=cabecalhos)
            with urlopen(tentativa, timeout=5) as resposta:
                self.assertEqual(resposta.status, 201)
            fila = self.ler_json('/api/consulta', **filtros)
            self.assertEqual(fila['total'], total)
            if total:
                self.assertEqual(fila['resultados'][0]['trecho_id'], trecho['trecho_id'])
        requisicao.add_header('Origin', 'https://outra-origem.example')
        with self.assertRaises(HTTPError) as erro:
            urlopen(requisicao, timeout=5)
        self.assertEqual(erro.exception.code, 403)
        erro.exception.close()
