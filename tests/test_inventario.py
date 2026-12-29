import csv
import unittest
from contextlib import closing

import acervo
import inventario_historico as inv


class InventarioPublico(unittest.TestCase):
    def test_fila_reproduz_base_sem_duplicar_trechos(self):
        with closing(acervo.abrir_banco(acervo.BASE_INICIAL)) as db:
            linhas = inv.inventario(db)
            ids = {r[0] for r in db.execute(
                "SELECT trecho_id FROM consulta_atual WHERE situacao_historico='historico_a_confirmar'")}
        self.assertEqual(len(linhas), len(ids))
        self.assertEqual({r['trecho_id'] for r in linhas}, ids)
        por_cep = {r['cep']: r for r in linhas}
        self.assertEqual(por_cep['75650-129']['nomes_documentados'], 'Praça Monte Castelo')
        self.assertEqual(por_cep['75650-082']['lei_da_via'], 'lei-64-1961')
        self.assertEqual(por_cep['75650-970']['etapa'], 'Registro especial')
        self.assertTrue(por_cep['75659-100']['tipo_especial'])
        with (acervo.RAIZ / 'INVENTARIO-HISTORICO.csv').open(encoding='utf-8-sig', newline='') as f:
            self.assertEqual(list(csv.DictReader(f, delimiter=';')),
                             [{k: '' if v is None else str(v) for k, v in r.items()} for r in linhas])
        self.assertEqual(inv.relatorio(linhas), (acervo.RAIZ / 'INVENTARIO-HISTORICO.md').read_text('utf-8'))
