from contextlib import closing
import csv
import json
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import acervo
import auditar_acervo
import varrer_historico


ROOT = Path(__file__).resolve().parents[1]


class TestAcervo(unittest.TestCase):
    def test_cep_rural_de_referencia_sem_vinculo_individual(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            pendentes = acervo.consultar(db, '', None, pendencia_cep='sem_cep_atual')['resultados']
            rurais = [f for f in pendentes if any(r['tipo'] == 'rural' for r in f.get('referencias_vias', []))]
            self.assertEqual(len(rurais), 10)
            def ids(fichas):
                return {f['trecho_id'] for f in fichas}

            rural = acervo.consultar(db, '', None, pendencia_cep='referencia_rural')['resultados']
            outras = acervo.consultar(db, '', None, pendencia_cep='pendencia_postal')['resultados']
            self.assertEqual(ids(rural), ids(rurais))
            self.assertEqual(ids(outras), ids(pendentes) - ids(rurais))
            estradas = {f['fonte_municipal_id'] for f in rurais if f['bairro'] == 'Zona rural'}
            self.assertEqual(estradas, {'lei-2192-2005', 'lei-2451-2008'})
            ponte, = [f for f in rurais if f['fonte_municipal_id'] == 'lei-3280-2017']
            self.assertEqual(ponte['nome_municipal_documentado'], 'Ponte Ovídio José dos Santos')
            self.assertEqual(ponte['bairro'], 'Região da Servânia')
            self.assertEqual(sum(f['bairro'] == 'Povoado de Marcelânia' for f in rurais), 3)
            self.assertEqual(sum(f['bairro'] == 'Povoado Espraiado' for f in rurais), 4)
            postais = acervo.consultar(db, '75658-899', None)['resultados']
            self.assertTrue(postais)
            for f in rurais:
                self.assertFalse(f['cep_publicado'])
                self.assertEqual(f['referencias_vias'][0]['cep'], '75658-899')
                self.assertNotIn(f['trecho_id'], {p['trecho_id'] for p in postais})

    def test_grafias_marcelania(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            def buscar(q, bairro=None):
                return acervo.consultar(db, q, bairro)['resultados']

            fichas = buscar('Marcelânia')
            self.assertEqual(len(fichas), 3)
            ids = {f['trecho_id'] for f in fichas}
            for grafia in ('Marcelândia', 'marcelandia', 'marcelania', 'Povoado de Marcelândia', 'Povoado Marcelânia'):
                self.assertEqual({f['trecho_id'] for f in buscar(grafia)}, ids)
            for ficha in fichas:
                via = ficha['nome_municipal_documentado']
                for resultados in (buscar(via + ' marcelandia'), buscar(via + ', Marcelândia'), buscar(via, 'Marcelândia')):
                    self.assertEqual([r['trecho_id'] for r in resultados], [ficha['trecho_id']])
            self.assertFalse(buscar('Marcelândia', 'Centro'))
            self.assertFalse(buscar('Marcelândia 75658-899'))

    def test_marcos_postais_so_aparecem_pelo_cep_com_filtro_proprio(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            fichas = acervo.consultar(db, '', None, pendencia_cep='marco_postal')['resultados']
            self.assertEqual(len(fichas), 33)
            self.assertEqual(sum(len(f['referencias_vias']) for f in fichas), 56)
            for f in fichas:
                self.assertTrue(f['revisao_nomes'])
                self.assertFalse(f['cep_publicado'])
                for ref in f['referencias_vias']:
                    self.assertEqual(ref['tipo'], 'marco')
                    self.assertTrue(db.execute(
                        'SELECT 1 FROM consulta_atual WHERE nome_postal_publicado=? AND bairro=? AND cep_publicado=?',
                        (ref['via'], ref['bairro'], ref['cep'])).fetchone())
            for cep, nome in [('75654-268', 'Rua 10-A'), ('75650-204', 'Rua Esperança')]:
                def nomes(filtro):
                    return {v['nome_municipal_documentado'] for v in
                            acervo.consultar(db, cep, None, pendencia_cep=filtro)['resultados']}
                self.assertNotIn(nome, nomes(None))
                self.assertIn(nome, nomes('marco_postal'))
            self.assertFalse(acervo.localizar(db, '', 'Centro', '75650-204', pendencia_cep='marco_postal'))

    def test_praca_da_catraca_e_marcos_dos_nordestinos(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            for termo in ('Praça do Morro do Catraca', 'Praça do Morro da Catraca'):
                ficha, = acervo.consultar(db, termo, None)['resultados']
                self.assertEqual(ficha['fonte_municipal_id'], 'lei-2463-2008')
                self.assertIsNone(ficha['cep_publicado'])
                self.assertEqual(ficha['referencias_vias'][0]['cep'], '75656-542')
            for cep in ('75650-646', '75650-644'):
                ficha, = acervo.consultar(db, cep, None, pendencia_cep='marco_postal')['resultados']
                self.assertEqual(ficha['fonte_municipal_id'], 'lei-2322-2007')
                self.assertIsNone(ficha['cep_publicado'])

    def test_rodovia_pedro_elias_tem_variantes_sem_cep_proprio(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            for termo in ('MIH-02', 'MIH 02', 'Rodovia Pedro Elias Neto', 'Rodovia Municipal Pedro Elias'):
                ficha, = acervo.consultar(db, termo, None)['resultados']
                self.assertEqual(ficha['fonte_municipal_id'], 'lei-2025-2003')
                self.assertIsNone(ficha['cep_publicado'])
                self.assertEqual(ficha['referencias_vias'][0]['cep'], '75656-124')
            self.assertFalse(acervo.consultar(db, 'MIH-02 75658-899', None)['resultados'])

    def test_ceps_de_referencia_por_bairro(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            fichas = acervo.consultar(db, '', None, pendencia_cep='cep_candidato')['resultados']
            ceps = set()
            for ficha in fichas:
                self.assertTrue(ficha['pendencia_trecho'])
                for ref in ficha['referencias_vias']:
                    cep = ref['cep']
                    ceps.add(cep)
                    with self.subTest(cep=cep):
                        postal, lei = acervo.localizar(db, '', ref['bairro'], cep)
                        self.assertEqual(postal['cep_publicado'], cep)
                        self.assertEqual(lei['trecho_id'], ficha['trecho_id'])
                        self.assertFalse(lei['cep_publicado'])
            self.assertEqual(len(ceps), 32)
            self.assertFalse(acervo.localizar(db, '', 'Morro da Saudade', '75650-587'))
            self.assertFalse(acervo.localizar(db, '', 'Centro', '75650-270'))

    def test_referencias_de_vias_nao_atribuem_cep_ao_equipamento(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            for nome, tipo, ceps in [
                ('Praça Benedito Ferreira dos Santos', 'entorno', ['75650-570', '75650-572', '75650-588']),
                ('Praça Renato Antônio Fernandes', 'obra', ['75654-384']),
                ('Quadra Poliesportiva Rosália Ribeiro da Silva', 'cnefe', ['75650-532']),
            ]:
                ficha, = acervo.consultar(db, nome, None)['resultados']
                self.assertFalse(ficha['cep_publicado'])
                self.assertEqual([(r['tipo'], r['cep']) for r in ficha['referencias_vias']],
                                 [(tipo, cep) for cep in ceps])
                for cep in ceps:
                    ids = {r['trecho_id'] for r in acervo.consultar(db, cep, None)['resultados']}
                    self.assertTrue(ids)
                    self.assertNotIn(ficha['trecho_id'], ids)

    def test_referencias_e_entorno_dos_locais_documentados(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            fichas = acervo.consultar(db, '', None, pendencia_cep='local_documentado')['resultados']
            referencias = {}
            for ficha in fichas:
                vias = ficha['referencias_vias']
                self.assertTrue(vias)
                for via in vias:
                    if via['tipo'] != 'entorno':
                        referencias[ficha['fonte_municipal_id']] = via['cep']
                    postais = acervo.consultar(db, via['cep'], None)['resultados']
                    self.assertNotIn(ficha['trecho_id'], {p['trecho_id'] for p in postais})
                    self.assertTrue(any(p['cep_publicado'] == via['cep'] for p in postais))
            self.assertEqual(referencias, {
                'lei-3267-2017': '75650-532', 'lei-4301-2026': '75654-384',
                'lei-1437-1996': '75650-094', 'lei-4072-2024': '75656-574',
            })

    def test_revisao_documental_separa_sem_atribuir_cep(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            ids = set()
            for filtro, total in [('local_documentado', 18), ('cep_candidato', 8), ('investigar_local', 43)]:
                fichas = acervo.consultar(db, '', None, pendencia_cep=filtro)['resultados']
                self.assertEqual(len(fichas), total)
                for ficha in fichas:
                    self.assertEqual(ficha['revisao_documental'], filtro)
                    self.assertFalse(ficha['cep_publicado'])
                    self.assertNotIn(ficha['trecho_id'], ids)
                    ids.add(ficha['trecho_id'])
                    if filtro == 'cep_candidato':
                        refs = ficha['referencias_vias']
                        self.assertEqual(len(refs), int(ficha['rotulo_revisao'].split()[0]))
                        self.assertTrue(all(r['tipo'] == 'candidato' and r['bairro'] and r['cep'] for r in refs))
                        self.assertFalse(ficha['cep_publicado'])
                    if filtro == 'local_documentado':
                        self.assertTrue(ficha['fundamento_revisao'])
            self.assertEqual(ids, set(acervo.REVISOES))
            self.assertEqual(ids, {r[0] for r in db.execute(
                "SELECT trecho_id FROM consulta_atual WHERE situacao_postal = 'sem_cep_nas_fontes'")})

    @classmethod
    def setUpClass(cls):
        cls.pasta = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.pasta.cleanup)
        cls.banco = Path(cls.pasta.name) / 'teste.sqlite3'
        cls.importar = cls.cli('importar')

    @classmethod
    def cli(cls, *args, banco=None):
        return subprocess.run(
            [sys.executable, '-X', 'utf8', str(ROOT / 'acervo.py'), '--banco', str(banco or cls.banco), *args],
            cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        )

    def consultar(self, *args, banco=None):
        result = self.cli('consultar', *args, banco=banco)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)['resultados']

    def test_importa_todas_as_linhas_sem_duplicar_ao_repetir(self):
        self.assertEqual(self.importar.returncode, 0, self.importar.stderr)
        repeticao = self.cli('importar')
        self.assertEqual(repeticao.returncode, 0, repeticao.stderr)
        with closing(sqlite3.connect(self.banco)) as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            contagem = dict(db.execute('SELECT fonte_id, count(*) FROM observacao_postal GROUP BY fonte_id'))
            self.assertEqual(contagem['lista-2025-12-bairro'], 1021)
            self.assertEqual(contagem['lista-2025-12-alfabetica'], 1021)
            self.assertEqual(contagem['lista-2025-10'], 35)
            self.assertEqual(contagem['lista-2024-11'], 970)
            self.assertEqual(contagem['lista-2025-01'], 970)
            self.assertEqual(contagem['lista-2025-01-bairro'], 970)
            self.assertEqual(db.execute('SELECT count(*) FROM ato_nome').fetchone()[0], 182)

    def test_vinculos_por_trecho_preservam_as_fontes_e_os_homonimos(self):
        esperados = {
            'lei-1503-1997': '75650-126', 'lei-165-1974': '75650-034',
            'lei-2759-2011': '75654-108', 'lei-1344-1995': '75654-332',
            'lei-84-1966': '75650-016', 'lei-29-1971': '75650-016',
            'lei-2067-2004': '75650-140',
            'lei-3851-2023': '75654-226', 'lei-3851-2023-segunda-etapa': '75654-328',
        }
        with closing(sqlite3.connect(self.banco)) as db:
            for ato, cep in esperados.items():
                with self.subTest(ato=ato):
                    self.assertEqual(db.execute('''SELECT c.cep_publicado FROM ato_nome a
                        JOIN consulta_v1 c USING (trecho_id) WHERE a.id = ?''', (ato,)).fetchall(), [(cep,)])
            self.assertEqual(db.execute('''SELECT DISTINCT nome_original FROM observacao_postal_v1
                WHERE trecho_canonico_id = (SELECT trecho_id FROM ato_nome WHERE id = 'lei-1503-1997')
                ORDER BY nome_original''').fetchall(), [('Rua Bom Retiro',), ('Rua X',)])

        centro, = self.consultar('Avenida Beira Lago')
        self.assertEqual((centro['bairro'], centro['cep_publicado']), ('Centro', '75650-140'))
        venezuela, = self.consultar('75650-161')
        self.assertEqual(venezuela['bairro'], 'Jardim Venezuela')
        self.assertEqual(venezuela['historico_nomes'], [])

    def test_busca_ceps_anteriores_e_preserva_trechos_sem_substituto(self):
        pares = {
            '75650-336': '75650-222', '75650-338': '75650-224', '75650-344': '75650-226',
            '75650-560': '75650-534', '75652-398': '75652-393', '75654-068': '75654-069',
        }
        for anterior, atual in pares.items():
            with self.subTest(anterior=anterior):
                self.assertEqual(self.consultar(anterior), [])
                ficha, = self.consultar(atual)
                self.assertNotIn(anterior, json.dumps(ficha, ensure_ascii=False))
        for cep in ('75650-416', '75650-500', '75650-658', '75652-340', '75652-342', '75652-346', '75652-350'):
            with self.subTest(cep=cep):
                self.assertEqual(self.consultar(cep), [])

    def test_nome_anterior_documentado_encontra_cep_por_bairro(self):
        resultado, = self.consultar('Rua 03', '--bairro', 'Jardim América')
        self.assertEqual(resultado['nome_municipal_documentado'], 'Rua Juvercina Cipriana da Silva')
        self.assertEqual(resultado['cep_publicado'], '75650-281')
        self.assertEqual(resultado['conferencia_correios'], 'pendente')
        self.assertEqual(resultado['historico_nomes'][0]['fonte_id'], 'lei-3119-2015')

    def test_nome_historico_textual_encontra_o_trecho_sem_virar_ato_ou_conferencia(self):
        trecho, = self.consultar('Rua do Comércio')
        self.assertEqual((trecho['bairro'], trecho['cep_publicado']), ('Centro', '75650-114'))
        self.assertEqual(trecho['nome_postal_publicado'], 'Rua Barão do Rio Branco')
        registro, = trecho['nomes_historicos']
        self.assertEqual((registro['ano'], registro['pagina'], registro['pagina_correspondencia']), (1896, 50, 42))
        self.assertEqual(trecho['historico_nomes'], [])
        self.assertEqual(trecho['conferencia_correios'], 'pendente')
        self.assertEqual(self.consultar('Rua do Comércio, Jardim América, CEP 75650-306'), [])
        for nome, cep in (('Rua Ganganelli', '75650-130'), ('Rua das Flores', '75650-072'),
                          ('Praça da Fonte Luminosa', '75650-144')):
            with self.subTest(nome=nome):
                resultado, = self.consultar(nome)
                self.assertEqual((resultado['bairro'], resultado['cep_publicado']), ('Centro', cep))
                self.assertTrue(any(registro['nome'] == nome for registro in resultado['nomes_historicos']))

    def test_planta_da_rua_25_e_limite_da_rua_14(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            def pesquisar(termo):
                return acervo.consultar(db, termo, None)['resultados']

            for termo in ('Avenida 25', 'Av. Vinte e Cinco, Centro', 'Rua Vinte e Cinco, Centro'):
                ficha, = pesquisar(termo)
                self.assertEqual((ficha['nome_postal_publicado'], ficha['cep_publicado']), ('Rua 25', '75650-156'))
                self.assertEqual(ficha['nomes_historicos'][0]['tipo_fonte'], 'planta municipal')
                self.assertEqual(ficha['situacao_historico'], 'historico_a_confirmar')
            self.assertEqual(pesquisar('Avenida 25, Setor Oeste'), [])
            self.assertEqual(pesquisar('Rua 14, Centro'), [])
            self.assertEqual({r['cep_publicado'] for r in pesquisar('Rua 14, Jardim América')},
                             {'75650-295', '75650-298'})
            self.assertIn('75650-970', {r['cep_publicado'] for r in pesquisar('Rua Dom Pedro II, Centro')})
            rio, = pesquisar('Rua Rio Grande do Sul, Centro')
            self.assertEqual(rio['cep_publicado'], '75650-094')
            self.assertIn('Rua 13 de Maio', rio['nota_trecho'])
            self.assertFalse(rio['historico_nomes'])

    def test_pracas_do_centro_preservam_fontes_e_nome_postal(self):
        for termo, cep, nome, paginas in [
            ('Monte Castelo', '75650-129', 'Praça do Mercado Municipal', {16, 20}),
            ('Praça Coronel Hermenegildo Lopes de Moraes', '75650-134', 'Praça do Coreto', {20}),
            ('Praça da Fonte Luminosa', '75650-144', 'Praça Doutor Raul Nunes', {20, 38}),
        ]:
            with self.subTest(termo=termo):
                ficha, = self.consultar(termo)
                self.assertEqual((ficha['cep_publicado'], ficha['nome_postal_publicado']), (cep, nome))
                self.assertEqual(ficha['bairro'], 'Centro')
                self.assertEqual(ficha['situacao_historico'], 'historico_a_confirmar')
                self.assertEqual({n['pagina'] for n in ficha['nomes_historicos']}, paginas)
                self.assertFalse(ficha['historico_nomes'])
                self.assertEqual(self.consultar(termo + ', Jardim Romano'), [])

    def test_noticia_de_epoca_vinculada_as_duas_avenidas(self):
        for nome, lei, mencao in (
            ('Avenida Dr. Alfredo Lopes de Morais', 'lei-27-1971', 'Avenida Alfredo Lopes'),
            ('Avenida Janhyme Vilela', 'lei-405-1980', 'Avenida Jahyme Afonso Vilela'),
        ):
            with self.subTest(nome=nome):
                trecho, = self.consultar(nome)
                ato, = (ato for ato in trecho['historico_nomes'] if ato['fonte_id'] == lei)
                self.assertIsNone(ato['data_publicacao'])
                noticia, = (registro for registro in trecho['nomes_historicos']
                            if registro['fonte_id'] == 'diario-da-manha-1981-07-17')
                self.assertEqual(noticia['nome'], mencao)
                self.assertEqual(noticia['data_uso'], '1981-07-17')
                self.assertEqual(noticia['tipo_fonte'], 'jornal de época')
                self.assertEqual(noticia['pagina'], 13)
                self.assertEqual(noticia['fonte_id'], 'diario-da-manha-1981-07-17')

    def test_variantes_de_jaime_vilela_e_jorive_costa_preservam_os_trechos(self):
        for cep, bairro, variantes in (
            ('75654-206', 'Vila Santos Dumont', (
                'Avenida Jaime Vilela', 'Avenida 101', 'Avenida Janhyme Vilela',
                'Avenida Jahyme Afonso Vilela', 'Avenida Jahyme Vilela', 'Avenida Jaime Afonso Vilela',
            )),
            ('75654-066', 'Setor Aeroporto', (
                'Rua 215', 'Rua Dr. Jorivê Guarany Costa', 'Rua Jorivê Guarani Costa', 'Rua Jorivê Costa',
            )),
        ):
            ficha, = self.consultar(cep)
            for nome in variantes:
                with self.subTest(nome=nome):
                    trecho, = self.consultar(nome, '--bairro', bairro)
                    self.assertEqual(trecho['trecho_id'], ficha['trecho_id'])
        resultados = self.consultar('Avenida Jaime Vilela')
        self.assertEqual({item['cep_publicado'] for item in resultados}, {'75654-206', '75654-120'})

    def test_primeiro_uso_copia_base_inicial_sem_sobrescrever_a_base_local(self):
        with tempfile.TemporaryDirectory() as pasta:
            local = Path(pasta) / 'morrinhos.sqlite3'
            with patch.object(acervo, 'BANCO', local):
                with closing(acervo.abrir_banco(local)) as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM observacao_postal').fetchone()[0], 5041)
                self.assertTrue(local.is_file())
                with closing(acervo.abrir_banco(local, escrita=True)) as db, db:
                    db.execute('CREATE TABLE marcador_local (id INTEGER)')
                with closing(acervo.abrir_banco(local)) as db:
                    db.execute('SELECT id FROM marcador_local')
            with closing(acervo.abrir_banco(acervo.BASE_INICIAL)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM ato_nome').fetchone()[0], 182)
                self.assertEqual(db.execute('SELECT count(*) FROM mudanca_local').fetchone()[0], 0)
                self.assertEqual(db.execute('SELECT count(*) FROM conferencia_correios').fetchone()[0], 0)
                db.execute('ATTACH DATABASE ? AS reimportado', (str(self.banco),))
                for tabela in ('fonte', 'bairro', 'trecho', 'observacao_postal', 'ato_nome', 'equivalencia_trecho', 'nome_historico'):
                    with self.subTest(tabela=tabela):
                        self.assertFalse(db.execute(f'SELECT * FROM main.{tabela} EXCEPT SELECT * FROM reimportado.{tabela}').fetchall())
                        self.assertFalse(db.execute(f'SELECT * FROM reimportado.{tabela} EXCEPT SELECT * FROM main.{tabela}').fetchall())
            with self.assertRaises(ValueError):
                acervo.abrir_banco(acervo.BASE_INICIAL, escrita=True)

    def test_homonimos_conservam_ids_e_ceps_separados(self):
        resultados = self.consultar('Rua 216')
        self.assertEqual({(r['bairro'], r['cep_publicado']) for r in resultados}, {
            ('Setor Aeroporto', '75654-123'), ('Vila Santos Dumont II', '75654-350')})
        self.assertEqual(len({r['trecho_id'] for r in resultados}), 2)
        self.assertEqual(self.consultar('75654-216'), [])
        self.assertEqual(self.consultar('Rua 16', '--bairro', 'Vila Santos Dumont II'), [])
        confirmado, = self.consultar('75654-350')
        self.assertEqual(confirmado['conferencia_correios'], 'confirmado')
        self.assertEqual(confirmado['conferido_em'], '2026-11-25')

    def test_mesmo_cep_com_nomes_distintos_preserva_pendencia(self):
        resultados = self.consultar('75650044')
        self.assertEqual({r['nome_postal_publicado'] for r in resultados}, {
            'Rua 18A'})
        self.assertFalse(any(r['divergencia_postal'] for r in resultados))
        self.assertTrue(all(r['conferencia_correios'] == 'pendente' for r in resultados))

    def test_cep_sem_hifen_na_origem_fica_pesquisavel(self):
        rua, = self.consultar('75656-534')
        self.assertEqual(rua['cep_publicado'], '75656-534')
        self.assertEqual({r['referencia'] for r in rua['observacoes_postais']}, {'2025-12-09'})

    def test_lei_sem_cep_encontra_logradouro(self):
        resultado, = self.consultar('Rua Esperança', '--bairro', 'São Francisco de Assis')
        self.assertEqual(resultado['nome_municipal_documentado'], 'Rua Esperança')
        self.assertIsNone(resultado['cep_publicado'])
        self.assertEqual(resultado['situacao_postal'], 'sem_cep_nas_fontes')

    def test_cep_geral_historico_tem_escopo_municipal(self):
        self.assertEqual(self.consultar('75650-000'), [])

    def test_cep_de_rancho_alegre_preserva_fonte_anterior_sem_duplicar_o_povoado(self):
        resultados = self.consultar('75659-100')
        atual, = [r for r in resultados if not r['historico_nomes']]
        vias = [r for r in resultados if r['historico_nomes']]
        self.assertEqual(len(vias), 8)
        self.assertEqual(len({r['trecho_id'] for r in resultados}), 9)
        for via in vias:
            self.assertEqual(via['situacao_postal'], 'cep_localidade')
            self.assertEqual(via['bairro'], 'Povoado Rancho Alegre')
            self.assertIsNone(via['nome_postal_publicado'])
            self.assertFalse(via['divergencia_postal'])
            self.assertEqual(via['observacoes_postais'], atual['observacoes_postais'])
        self.assertEqual(atual['nome_postal_publicado'], 'Rancho Alegre')
        self.assertEqual(atual['conferencia_correios'], 'confirmado')
        self.assertFalse(atual['bairro'])
        self.assertFalse(atual['historico_nomes'])
        with tempfile.TemporaryDirectory() as pasta:
            banco = Path(pasta) / 'rancho.sqlite3'
            self.assertEqual(self.cli('backup', str(banco)).returncode, 0)
            with closing(sqlite3.connect(banco)) as db:
                obs, = db.execute("SELECT id FROM observacao_postal WHERE fonte_id='lista-2025-01' AND cep='75659-100'").fetchone()
            retorno = self.cli('registrar-conferencia', str(obs), '--data', '2026-11-25',
                               '--resultado', 'confirmado', '--responsavel', 'Teste', '--endereco', 'Rancho Alegre',
                               '--evidencia', 'Consulta de teste', banco=banco)
            self.assertEqual(retorno.returncode, 0, retorno.stderr)
            ficha, = [r for r in self.consultar('75659-100', banco=banco) if not r['historico_nomes']]
            self.assertEqual(ficha['trecho_id'], atual['trecho_id'])
            self.assertIn('lista-2025-01', {obs['fonte_id'] for obs in ficha['observacoes_postais']})

    def test_conferencia_fica_associada_apenas_a_observacao_escolhida(self):
        banco = Path(self.pasta.name) / 'conferencia.sqlite3'
        with closing(sqlite3.connect(self.banco)) as origem, closing(sqlite3.connect(banco)) as destino:
            origem.backup(destino)
        resultados = self.consultar('75650-044', banco=banco)
        escolhido = next(r for r in resultados if r['fonte_postal_id'] == 'lista-2025-12-bairro')
        result = self.cli(
            'registrar-conferencia', str(escolhido['observacao_postal_id']),
            '--data', '2026-11-24', '--responsavel', 'Operador de teste',
            '--resultado', 'confirmado', '--endereco', 'Rua 18A, Setor Oeste',
            '--evidencia', 'Consulta simulada no banco temporário de teste', banco=banco,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        resultados = self.consultar('75650-044', banco=banco)
        self.assertEqual({r['fonte_postal_id']: r['conferencia_correios'] for r in resultados}, {
            'lista-2025-12-bairro': 'confirmado',
        })

    def test_mudanca_com_lei_une_listas_sem_apagar_o_endereco_anterior(self):
        resultado, = self.consultar('Avenida Central', '--bairro', 'Conjunto Habitacional Monte Verde')
        self.assertEqual(resultado['nome_postal_publicado'], 'Avenida Padre Kleibe França Ribeiro')
        self.assertEqual(resultado['cep_publicado'], '75652-396')
        self.assertIn('Avenida Central', {a['nome_anterior'] for a in resultado['historico_nomes']})
        self.assertFalse(resultado['divergencia_postal'])

    def test_exportacao_excel_mantem_texto_literal_e_protege_celulas(self):
        banco = Path(self.pasta.name) / 'exportacao.sqlite3'
        with closing(sqlite3.connect(self.banco)) as origem, closing(sqlite3.connect(banco)) as destino:
            origem.backup(destino)
            destino.execute("UPDATE ato_nome SET trecho_no_ato = ? WHERE id = 'lei-2295-2007'", (' =1+1',))
            destino.commit()
        arquivo = banco.with_suffix('.csv')
        resultado = self.cli('exportar', str(arquivo), banco=banco)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        with arquivo.open(encoding='utf-8-sig', newline='') as saida:
            avenida = next(linha for linha in csv.DictReader(saida, delimiter=';')
                           if linha['cep_publicado'] == '75652-396')
        self.assertEqual(avenida['trecho_documentado'], "' =1+1")
        resultado, = self.consultar('75652-396', banco=banco)
        self.assertEqual(resultado['trecho_documentado'], ' =1+1')
        bytes_validos = arquivo.read_bytes()
        repeticao = self.cli('exportar', str(arquivo), banco=banco)
        self.assertNotEqual(repeticao.returncode, 0)
        self.assertEqual(arquivo.read_bytes(), bytes_validos)

    def test_backup_restaurado_conserva_ids_e_historico(self):
        copia = Path(self.pasta.name) / 'copia.sqlite3'
        resultado = self.cli('backup', str(copia))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.consultar('Rua 03', '--bairro', 'Jardim América', banco=copia),
                         self.consultar('Rua 03', '--bairro', 'Jardim América'))
        with closing(sqlite3.connect(copia)) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])

    def test_busca_ampla_por_bairro_mantem_as_correspondencias(self):
        resultados = self.consultar('Rua', '--bairro', 'Setor Aeroporto')
        ruas = {r['nome_postal_publicado'] for r in resultados if r['bairro'] == 'Setor Aeroporto'}
        self.assertIn('Rua 216', ruas)
        self.assertIn('Rua João Ferreira de Macedo', ruas)
        self.assertNotIn('Rua Juvercina Cipriana da Silva', ruas)

    def test_revisao_de_ato_remove_vinculo_anterior_e_mantem_as_fontes(self):
        caminho = Path(self.pasta.name) / 'revisao.sqlite3'
        self.assertEqual(self.cli('backup', str(caminho)).returncode, 0)
        dados = json.loads((ROOT / 'dados/fontes.json').read_text(encoding='utf-8'))
        ato = next(ato for ato in dados['atos'] if ato['id'] == 'lei-2295-2007')
        del ato['registros_postais_anteriores']
        with closing(acervo.abrir_banco(caminho, escrita=True)) as db, db:
            acervo.importar_ato(db, ato)
            self.assertEqual(db.execute("SELECT count(*) FROM equivalencia_trecho WHERE ato_id = 'lei-2295-2007'").fetchone()[0], 0)
            origens = db.execute("SELECT count(*) FROM observacao_postal WHERE cep = '75652-396'").fetchone()[0]
            self.assertEqual(origens, 5)

    def test_certidoes_grupo_d_preservam_trechos_sem_cep(self):
        datas = {
            '1.939': '2002-11-20', '2.025': '2003-09-09', '2.041': '2003-11-26',
            '2.192': '2005-09-29', '2.451': '2008-08-25', '2.463': '2008-09-23',
            '2.478': '2008-12-15', '3.280': '2017-10-19', '3.340': '2018-08-24',
        }
        with closing(sqlite3.connect(self.banco)) as db:
            for numero, data in datas.items():
                with self.subTest(numero=numero):
                    linhas = db.execute('''
                        SELECT a.data_publicacao, a.vigencia_desde, c.situacao_postal
                        FROM ato_nome a JOIN consulta_v1 c ON c.trecho_id = a.trecho_id
                        WHERE a.numero = ?
                    ''', (numero,)).fetchall()
                    self.assertEqual(linhas, [(data, data, 'sem_cep_nas_fontes')])

    def test_reimportacao_corrige_nota_do_mesmo_exemplar_assinado(self):
        caminho = Path(self.pasta.name) / 'certidao.sqlite3'
        self.assertEqual(self.cli('backup', str(caminho)).returncode, 0)
        dados = json.loads((ROOT / 'dados/fontes.json').read_text(encoding='utf-8'))
        ato = next(a for a in dados['atos'] if a['id'] == 'lei-2478-2008')
        with closing(acervo.abrir_banco(caminho, escrita=True)) as db, db:
            db.execute("UPDATE fonte SET nota = 'Sem data' WHERE id = ?", (ato['id'],))
            acervo.importar_ato(db, ato)
            nota = db.execute('SELECT nota FROM fonte WHERE id = ?', (ato['id'],)).fetchone()[0]
            self.assertEqual(nota, ato['nota'])
            with self.assertRaisesRegex(ValueError, 'Mantenha a fonte original'):
                acervo.importar_ato(db, ato | {'referencia': '2008-12-15', 'nota': 'Outra edição'})

    def test_importacao_recusa_mudar_origem_de_fonte_existente(self):
        caminho = Path(self.pasta.name) / 'fontes.sqlite3'
        self.assertEqual(self.cli('backup', str(caminho)).returncode, 0)
        dados = json.loads((ROOT / 'dados/fontes.json').read_text(encoding='utf-8'))
        fonte = dados['listas'][0] | {'referencia': '2030-01-01'}
        with closing(acervo.abrir_banco(caminho, escrita=True)) as db, db:
            with self.assertRaisesRegex(ValueError, 'Mantenha a fonte original'):
                acervo.importar_lista(db, fonte)

    def test_fonte_fora_da_pasta_do_acervo_e_recusada(self):
        caminho = Path(self.pasta.name) / 'fora.sqlite3'
        pdf = Path(self.pasta.name) / 'arquivo.pdf'
        pdf.write_bytes((ROOT / 'fontes/leis/lei-2295-2007.pdf').read_bytes())
        dados = json.loads((ROOT / 'dados/fontes.json').read_text(encoding='utf-8'))
        ato = next(ato for ato in dados['atos'] if ato['id'] == 'lei-2295-2007') | {'arquivo': os.fspath(pdf)}
        with closing(acervo.abrir_banco(caminho, escrita=True)) as db, db:
            with self.assertRaisesRegex(ValueError, 'pasta do acervo'):
                acervo.importar_ato(db, ato)

    def test_boletim_posterior_preserva_a_situacao_da_lista_integral(self):
        caminho = Path(self.pasta.name) / 'boletim.sqlite3'
        self.assertEqual(self.cli('backup', str(caminho)).returncode, 0)
        with closing(sqlite3.connect(caminho)) as db, db:
            db.execute('''INSERT INTO fonte (id, tipo, referencia, url, abrangencia)
                VALUES ('boletim-teste', 'lista_postal', '2026-01-01', 'https://example.org', 'complementar')''')
            db.execute('''INSERT INTO observacao_postal (trecho_id, fonte_id, pagina, linha, nome_original,
                nome_chave, bairro_original, cep_original, cep)
                SELECT trecho_id, 'boletim-teste', 1, 1, nome_original, nome_chave, bairro_original,
                       cep_original, cep FROM observacao_postal
                WHERE fonte_id = 'lista-2025-12-bairro' AND cep = '75650-281' ''')
        resultado, = self.consultar('Rua 03', '--bairro', 'Jardim América', banco=caminho)
        self.assertEqual(resultado['situacao_postal'], 'publicado_lista_complementar')
        vizinhos = self.consultar('Rua 216', '--bairro', 'Setor Aeroporto', banco=caminho)
        self.assertTrue(any(r['situacao_postal'] == 'publicado_ultima_lista' for r in vizinhos))

    def test_denominacao_repetida_em_lei_posterior_conserva_ambos_os_atos(self):
        resultado, = self.consultar('Rua Edma Ramos', '--bairro', 'Povoado Espraiado')
        self.assertEqual([ato['numero'] for ato in resultado['historico_nomes']], ['2.475', '3.045'])

    def test_espraiado_avenida_unica_conserva_as_duas_redacoes(self):
        antiga, = self.consultar('Avenida José Ferreira Machado')
        atual, = self.consultar('Avenida José Fernandes Machado')
        self.assertEqual(antiga['trecho_id'], atual['trecho_id'])
        self.assertEqual(atual['nome_municipal_documentado'], 'Avenida José Fernandes Machado')
        self.assertIsNone(atual['cep_publicado'])
        self.assertEqual([a['numero'] for a in atual['historico_nomes']], ['2.475', '3.045'])

    def test_espraiado_redacoes_da_mesma_lista_sem_cep_inferido(self):
        ids = set()
        for antes, depois in [('Rua Joaquim Beija', 'Rua Joaquim Beijo'),
                              ('Rua Luzia Cândido M. dos Santos', 'Rua Luíza Mesquita dos Santos')]:
            for nome in (antes, depois):
                ficha, = self.consultar(nome, '--bairro', 'Povoado Espraiado')
                ids.add(ficha['trecho_id'])
                self.assertEqual(ficha['nome_municipal_documentado'], depois)
                self.assertIsNone(ficha['cep_publicado'])
                self.assertEqual([a['numero'] for a in ficha['historico_nomes']], ['2.475', '3.045'])
                self.assertEqual(ficha['revisao_documental'], 'investigar_local')
        self.assertEqual(len(ids), 2)

    def test_renomeacao_parcial_da_perimetral_preserva_os_limites(self):
        resultados = self.consultar('Avenida Perimetral')
        trechos = [
            r for r in resultados if any(ato['fonte_id'] == 'lei-3066-2014' for ato in r['historico_nomes'])
        ]
        ceps = {'75654-370', '75656-292', '75656-392'}
        self.assertEqual(len(trechos), len(ceps))
        self.assertEqual({r['cep_publicado'] for r in trechos}, ceps)
        for trecho in trechos:
            with self.subTest(cep=trecho['cep_publicado']):
                ato, = (a for a in trecho['historico_nomes'] if a['fonte_id'] == 'lei-3066-2014')
                self.assertEqual(ato['trecho_no_ato'], 'Entre a Avenida do Trabalhador e a Estrada do Café')
                self.assertEqual(trecho['nome_municipal_documentado'], 'Anel Viário Jadir Machado da Silva')
        for nome in ('Avenida Presidente Getúlio Vargas', 'Avenida Jadir Machado da Silva'):
            self.assertEqual({trecho['cep_publicado'] for trecho in self.consultar(nome)}, ceps)

    def test_busca_entende_abreviacao_e_bairro_digitado_com_o_nome(self):
        casos = (
            ('Av. Central, Setor Monte Verde', '75652-396'),
            ('R. 03, Jardim America', '75650-281'),
        )
        for entrada, cep in casos:
            with self.subTest(entrada=entrada):
                resultado, = self.consultar(entrada)
                self.assertEqual(resultado['cep_publicado'], cep)

    def test_busca_de_cep_rotulado_preserva_os_resultados_ambiguos(self):
        esperados = self.consultar('75650-044', '--bairro', 'Setor Oeste')
        self.assertEqual(len(esperados), 1)
        self.assertEqual(self.consultar('CEP 75650044, Setor Oeste'), esperados)

    def test_bairro_abreviado_mantem_mesma_busca_quando_nome_completo_e_conhecido(self):
        resultado, = self.consultar('Rua 216', '--bairro', 'Aeroporto')
        self.assertEqual(resultado['bairro'], 'Setor Aeroporto')
        self.assertEqual(resultado['cep_publicado'], '75654-123')

    def test_endereco_copiado_aceita_numero_quadra_localidade_e_cep_formatado(self):
        resultado, = self.consultar('R. 03, nº 44, Qd. 8, Jardim América, Morrinhos - GO, CEP 75.650-281')
        self.assertEqual(resultado['cep_publicado'], '75650-281')
        self.assertEqual(resultado['nome_municipal_documentado'], 'Rua Juvercina Cipriana da Silva')

    def test_bairro_no_fim_funciona_sem_virgula(self):
        resultado, = self.consultar('Rua 216 Vila Santos Dumont II')
        self.assertEqual(resultado['cep_publicado'], '75654-350')

    def test_nome_com_palavras_fora_de_ordem_continua_localizavel(self):
        resultados = self.consultar('Silva Juvercina', '--bairro', 'Jardim América')
        self.assertEqual(resultados[0]['cep_publicado'], '75650-281')

    def test_grafia_aproximada_retorna_sugestao_sem_confirmar_identidade(self):
        resposta = self.cli('consultar', 'Rua Juvercna', '--bairro', 'Jardim América')
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        dados = json.loads(resposta.stdout)
        self.assertEqual(dados['criterio'], 'aproximada')
        self.assertEqual(dados['resultados'][0]['cep_publicado'], '75650-281')

    def test_cep_especifico_conflitante_e_numero_de_rua_nao_sao_aproximados(self):
        self.assertEqual(self.consultar('Rua 03, Jardim América, CEP 75654-069'), [])
        self.assertEqual(self.consultar('Rua 21699', '--bairro', 'Setor Aeroporto'), [])
        self.assertEqual(self.consultar('CEP 75654-069, Morrinhos - CE'), [])

    def test_cep_geral_com_nome_nao_esconde_o_registro_da_via(self):
        resposta = self.cli('consultar', 'Rua 03, Jardim América, CEP 75650-000')
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        dados = json.loads(resposta.stdout)
        self.assertEqual(dados['resultados'][0]['cep_publicado'], '75650-281')
        self.assertTrue(dados['cep_geral_informado'])

    def test_rua_210_preserva_tres_atos_e_rastreia_observacao_postal(self):
        resultado, = self.consultar('Rua 210', '--bairro', 'Setor Aeroporto')
        self.assertEqual(resultado['cep_publicado'], '75654-064')
        self.assertEqual([r['numero'] for r in resultado['historico_nomes']], ['1.448', '2.311', '2.822'])
        self.assertEqual(resultado['conferencia_correios'], 'pendente')

    def test_rua_fc03_preserva_os_tres_trechos_documentados(self):
        resultados = self.consultar('Rua FC03')
        ceps = {r['cep_publicado'] for r in resultados if r['fonte_municipal_id'] == 'lei-2793-2011'}
        self.assertEqual(ceps, {'75652-366', '75652-482', '75652-446'})

    def test_numero_no_nome_da_rua_e_distinto_de_numero_predial(self):
        dados = self.consultar('Rua nº 19, Vila Bela')
        self.assertEqual([r['cep_publicado'] for r in dados], ['75654-000'])
        self.assertEqual(self.consultar('Rua 19, Vila Bela'), dados)

    def test_conciliacao_das_listas_preserva_fontes_e_divergencias(self):
        rua, = self.consultar('75654-147')
        self.assertEqual(rua['situacao_postal'], 'publicado_ultima_lista')
        self.assertEqual(rua['conferencia_correios'], 'pendente')
        self.assertEqual({r['bairro_original'] for r in rua['observacoes_postais']},
                         {'Setor Aeroporto III'})
        divergentes = self.consultar('75652-150')
        self.assertEqual({r['nome_postal_publicado'] for r in divergentes}, {'Rua CR-2'})

    def test_busca_por_cardinais_preserva_trechos_e_bairro(self):
        for escrito, numerico in [('Rua três', 'Rua 03'), ('R. vinte e dois', 'Rua 22'),
                                  ('Rua duzentos e dezesseis', 'Rua 216'),
                                  ('Rua nº três, Jardim América', 'Rua 3, Jardim América')]:
            with self.subTest(escrito=escrito):
                esperado = self.consultar(numerico)
                self.assertTrue(esperado)
                self.assertEqual(self.consultar(escrito), esperado)
        self.assertEqual(acervo.via_numerada('avenida duas'), 'avenida 2')
        self.assertIsNone(acervo.via_numerada('rua tres marias'))

    def test_cardinal_sem_tipo_de_via_respeita_bairro(self):
        for escrito, numerico in [('três', '3'), ('vinte e dois', '22'),
                                  ('duzentos e dezesseis', '216')]:
            with self.subTest(escrito=escrito):
                esperado = self.consultar(numerico)
                self.assertTrue(esperado)
                self.assertEqual(self.consultar(escrito), esperado)
        dados = self.consultar('três', '--bairro', 'Jardim América')
        self.assertEqual(dados, self.consultar('03', '--bairro', 'Jardim América'))
        self.assertEqual([r['cep_publicado'] for r in dados], ['75650-281'])
        self.assertEqual(acervo.via_numerada('rua tres'), 'rua 3')
        self.assertIsNone(acervo.via_numerada('tres marias'))

    def test_numeros_por_extenso_acima_de_mil(self):
        for escrito, numero in [('zero', '0'), ('cem', '100'), ('mil', '1000'),
                                 ('mil e um', '1001'), ('mil duzentos e trinta e quatro', '1234'),
                                 ('dois mil e vinte e quatro', '2024'), ('cem mil', '100000'),
                                 ('um milhão e duzentos mil', '1200000')]:
            with self.subTest(escrito=escrito):
                for tipo in ('', 'Rua ', 'Avenida '):
                    self.assertEqual(acervo.via_numerada(tipo + escrito),
                                     acervo.via_numerada(tipo + numero))
        self.assertIsNone(acervo.via_numerada('mil e'))
        self.assertIsNone(acervo.via_numerada('e dois mil'))
        self.assertIsNone(acervo.via_numerada('tres mil marias'))

    def test_auditoria_separa_cep_ausente_de_grafia_alterada_entre_edicoes(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            resumo, _ = auditar_acervo.cobertura(db)
        comparacao = resumo['comparacao_listas_integrais']
        self.assertEqual(resumo['registros_da_lista_integral'], 1021)
        self.assertEqual(len(comparacao['ceps_so_na_anterior']), 14)
        self.assertIn('75659-100', comparacao['ceps_so_na_anterior'])
        self.assertNotIn('75650-294', comparacao['ceps_so_na_anterior'])

    def test_pistas_postais_mostram_fontes_e_vinculos_documentados(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            resumo, _ = auditar_acervo.cobertura(db, listar_pistas=True)
        pistas = {pista['cep']: pista for pista in resumo['comparacao_listas_integrais']['pistas']}
        dalmes = pistas['75650-294']
        self.assertEqual(dalmes['anterior'][0]['nome'], 'Rua 15')
        self.assertEqual(dalmes['atual'][0]['nome'], 'Rua Dalmes Antônio de Oliveira')
        self.assertTrue(dalmes['vinculo_documentado'])
        self.assertTrue(pistas['75654-596']['vinculo_documentado'])
        self.assertTrue(pistas['75650-042']['vinculo_documentado'])
        self.assertFalse(pistas['75650-044']['vinculo_documentado'])
        boletim = next(b for b in resumo['comparacao_boletins'] if b['anterior'] == 'lista-2025-10')
        self.assertNotIn('ceps_so_na_atual', boletim)
        rua214 = next(pista for pista in boletim['pistas'] if pista['cep'] == '75654-069')
        self.assertEqual(rua214['anterior'][0]['nome'], 'RUA 214')
        self.assertTrue(rua214['vinculo_documentado'])

    def test_retificacao_da_rua_04_preserva_grafia_postal_e_homonimo(self):
        legal, = self.consultar('Rua 04', '--bairro', 'Jardim Santa Terezinha I')
        self.assertEqual(legal['nome_municipal_documentado'], 'Rua Eurípedes Mariano da Silva')
        self.assertEqual(legal['cep_publicado'], '75654-596')
        self.assertEqual(legal['nome_postal_publicado'], 'Rua Eurípedes Mariano Borges')
        self.assertEqual([ato['numero'] for ato in legal['historico_nomes']], ['1.575', '1.594'])
        self.assertNotIn(legal['trecho_id'], {r['trecho_id'] for r in self.consultar('75654-616')})

    def test_cnefe_2010_registra_grafias_alternativas_sem_exportar_numero_predial(self):
        caminho = Path(self.pasta.name) / 'cnefe-2010.zip'
        linha = bytearray(b' ' * 558)
        linha[:7] = b'5213806'
        linha[16:19] = b'RUA'
        nome = b'DOMINGOS RICARDO DE SOUZA OU RUA 4'
        linha[66:66 + len(nome)] = nome
        linha[126:131] = b'12345'
        linha[351:357] = b'CENTRO'
        linha[550:558] = b'75650000'
        with ZipFile(caminho, 'w') as arquivo:
            arquivo.writestr('52138060500.TXT', bytes(linha) + b'\r\n')
        resumo = auditar_acervo.cruzar_cnefe(caminho, [], ano=2010, listar_pistas=True)
        self.assertEqual(resumo['linhas_lidas'], 1)
        self.assertEqual(resumo['variantes_explicitas'][0]['nomes'],
                         ['rua domingos ricardo de souza', 'rua 4'])
        self.assertNotIn('12345', json.dumps(resumo))

    def test_varredura_inclui_todos_os_trechos_com_nome_e_preserva_homonimos(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            alvos = varrer_historico.alvos_do_acervo(db)
            total = db.execute("SELECT count(*) FROM consulta_v1 WHERE situacao_postal <> 'cep_geral_historico'").fetchone()[0]
        self.assertEqual(len(alvos), total)
        indice = varrer_historico.formar_indice(alvos)
        self.assertTrue(all(alvo['termos'] for alvo in alvos.values()))
        achados = varrer_historico.buscar_pagina(indice, 'Na R. 0216 de Morrinhos')
        self.assertEqual({alvos[trecho]['bairro'] for trecho, _ in achados}, {'Setor Aeroporto', 'Vila Santos Dumont II'})

    def test_varredura_sinaliza_pdf_ausente_com_resultado_indeterminado(self):
        with closing(acervo.abrir_banco(self.banco)) as db:
            catalogo = {'fontes': [{'id': 'ausente', 'arquivo': 'ausente.pdf'}], 'ocorrencias_conferidas': []}
            resumo = varrer_historico.varrer(db, catalogo, Path(self.pasta.name))
        self.assertEqual(resumo['fontes'][0]['estado'], 'pdf_ausente')
        self.assertTrue(all(not reg['ocorrencias'] for reg in resumo['registros']))


if __name__ == '__main__':
    unittest.main()
