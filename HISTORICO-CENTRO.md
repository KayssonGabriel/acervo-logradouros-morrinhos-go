# Centro · investigação dos nomes de logradouros

[44 fichas no inventário](INVENTARIO-HISTORICO.md#centro) · [Planejamento](PLANO.md) · [Catálogo das fontes](dados/pesquisa-historica.json)

**42 logradouros e dois registros de atendimento postal** compõem a fila do Centro. A base pública inclui ainda quatro fichas do bairro com histórico legislativo associado, fora desta fila. A comparação abrangeu os 44 registros. A leitura de documentos nesta rodada concentrou-se nas praças.

## Três praças verificadas

| Busca | Resultado postal no Centro | O que o documento permite afirmar |
|---|---|---|
| Praça Monte Castelo | Praça do Mercado Municipal · 75650-129 | O [edital de revitalização de 2017, anexo I, item 5.1, p. 16](https://morrinhos.go.gov.br/wp-content/uploads/2023/11/Tomada-de-Precos-no-02-17-Edital.pdf#page=16) identifica a Praça do Mercado ao lado do antigo Mercado Municipal. A [Prefeitura usa os dois nomes](https://morrinhos.go.gov.br/praca-monte-castelo/). O plano de saúde também faz a correspondência. |
| Praça Coronel Hermenegildo Lopes de Moraes | Praça do Coreto · 75650-134 | A legenda da foto no [Plano Municipal de Saúde, p. 20](https://morrinhos.go.gov.br/wp-content/uploads/2024/04/PLANO-MUNICIPAL-DE-SAUDE-MORRINHOS-2022-a-2025.pdf#page=20) identifica a praça pelo nome completo e pelo popular. A Avenida Senador Hermenegildo de Morais, 75650-122, continua separada. |
| Praça da Fonte Luminosa | Praça Doutor Raul Nunes · 75650-144 | O [mesmo plano, p. 20](https://morrinhos.go.gov.br/wp-content/uploads/2024/04/PLANO-MUNICIPAL-DE-SAUDE-MORRINHOS-2022-a-2025.pdf#page=20) confirma o nome popular já documentado por Maria Lúcia Fonseca em 1997, p. 38. |

As três fichas conservam os CEPs da [lista por bairro de dezembro de 2025, p. 1](https://morrinhos.go.gov.br/wp-content/uploads/2025/12/Morrinhos-09_12_2025_Ordem-de-Bairro.pdf#page=1). O plano é de julho de 2021 e cobre 2022 a 2025. As datas dos documentos indicam uso dos nomes. Ainda faltam o ato de denominação de cada praça e a data de vigência. Os quatro registros de fonte acrescentados não criam novas vias.

## Conferência das edições postais

- 41 dos 42 códigos dos logradouros aparecem nas listas de novembro de 2024 e janeiro de 2025. O 75650-129 aparece no [boletim de outubro de 2025](https://morrinhos.go.gov.br/wp-content/uploads/2025/10/NOVOS-CEPS.pdf) e nas duas listas de dezembro. A primeira ocorrência no acervo não determina a criação do CEP.
- Os códigos 75650-959 e 75650-970 identificam o serviço de retirada e a agência dos Correios. Pesquisar o histórico da Rua Dom Pedro II pela ficha 75650-120. Manter os dois serviços separados.
- A primeira linha do relatório de auditoria por bairro considera a lista integral. O inventário inclui também os registros complementares da base pública. Isso explica a diferença entre 42 e 44.

## Triagem do IBGE

No [CNEFE 2022 de Morrinhos](https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/Censo_Demografico_2022/Arquivos_CNEFE/CSV/Municipio/52_GO/5213806_MORRINHOS.zip), selecionar a localidade CENTRO, reunir tipo, título e nome do logradouro e aplicar a função `chave` de `busca.py` aos dois lados. Dos 42 nomes postais, 35 têm correspondência textual. Essa comparação não atesta a extensão do CEP nem a história do nome. Conferir os sete restantes da seguinte forma.

| Nome postal | Pista e próxima verificação |
|---|---|
| Praça do Mercado Municipal · 75650-129 | Pesquisar Monte Castelo e Mercado nos atos de denominação. A correspondência municipal está documentada acima. |
| Praça do Coreto · 75650-134 | A face 0035P/005/001 registra “PRACA DO CORRETO OU DONA FIICA”. Comparar com a praça fotografada e a planta do Centro antes de aceitar outra variante. A Avenida Dona Fiica do Jardim Romano permanece separada. |
| Rua 25 · 75650-156 | A face 0001P/007/003 registra Rua Vinte e Cinco. Confirmar os extremos e o tipo da via na planta. |
| Rua 5 · 75650-112 | Localizar a quadra no Centro e descartar homônimos dos setores vizinhos. |
| Rua 10 · 75650-148 | Comparar a planta do Centro com as faces das ruas numeradas na divisa. |
| Rua Manoel de Freitas · 75650-118 | Retomar o [recorte dos três bairros](pesquisa-cartografica/trechos-em-pesquisa.html#rua-manoel-de-freitas). Não confundir com a praça do Cristo Redentor. |
| Passagem de Pedestre · 75650-102 | Buscar o acesso em plantas de quadra e projetos de urbanização. O rótulo postal não individualiza os pontos de entrada e saída. |

## Ordem de retomada

1. **Rua 25 e Rua Rio Grande do Sul.** A segunda já tem correspondência textual. A face 0018P/001/002 também menciona Rua 14. Comparar o [recorte da Praça W.A.](pesquisa-cartografica/trechos-em-pesquisa.html#praca-wa) com as denominações do Jardim América. Não unificar os códigos pela numeração.
2. **Três leis com alcance territorial pendente.** Verificar os limites históricos de Rua São Miguel, Rua Belo Horizonte e Rua Uberlândia nas [fichas das ruas Major, Maestro e Minervino](PENDENCIAS-CEP.md#ceps-de-referência-pesquisáveis-por-bairro). Preservar a distinção entre a lei da via e a confirmação de cada trecho.
3. **Três nomes já pesquisáveis em fonte histórica.** Procurar os atos relativos a Rua das Flores, Rua do Comércio e Rua Ganganelli, vinculadas respectivamente a Avenida Coronel Pedro Nunes, Rua Barão do Rio Branco e Rua Minas Gerais no Centro. Consultar as páginas de correspondência no [catálogo](dados/pesquisa-historica.json).
4. **Demais registros.** Usar a fila do inventário e a planta original. Registrar as fontes consultadas e o motivo de qualquer decisão. Ao esgotar as fontes públicas, avançar para o Setor Oeste e manter o caso aberto.
