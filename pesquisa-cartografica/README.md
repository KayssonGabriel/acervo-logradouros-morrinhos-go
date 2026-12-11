# Caderno público de investigação cartográfica

O [relatório de pendências de CEP](../PENDENCIAS-CEP.md) lista as 86 fichas sem vínculo na base pública e indica o que falta em cada uma.

Pesquisa sobre logradouros, nomes anteriores e CEPs de **Morrinhos, Goiás (IBGE 5213806)**. A edição de 11 de dezembro de 2026 reúne **153 fichas**, entre casos já documentados e investigações em andamento. As fichas indicam as fontes consultadas, as referências que aparecem nos mapas e os pontos que ainda dependem de comprovação.

Este caderno é documentação. O programa consulta o catálogo e o banco do acervo. Um CEP citado como hipótese, uma rua localizada no mapa ou um nome usado em placa só passa ao buscador depois da conferência do vínculo correspondente.

## Abrir em outro computador

Para ler o mapa, baixe o repositório pelo menu **Code → Download ZIP** do GitHub, extraia a pasta e abra `pesquisa-cartografica/trechos-em-pesquisa.html` no navegador. Mantenha as imagens na mesma pasta do HTML. Os recortes funcionam sem instalação. Os links para as fontes oficiais abrem pela internet.

Para continuar a pesquisa com Git, clone o repositório e trabalhe em uma ramificação própria.

```powershell
git clone https://github.com/KayssonGabriel/acervo-logradouros-morrinhos-go.git
cd acervo-logradouros-morrinhos-go
git switch -c codex/continuar-pesquisa-cartografica
Start-Process .\pesquisa-cartografica\trechos-em-pesquisa.html
```

Se o repositório já estiver neste computador, execute `git fetch origin` e crie a ramificação com `git switch -c codex/continuar-pesquisa-cartografica origin/main`. Preserve as alterações locais em andamento antes de trocar de ramificação. O clone traz o caderno e a base inicial pública. Para abrir o buscador e preparar um banco de trabalho, siga as instruções do projeto. [Executar o buscador](../README.md#começar)

## Onde retomar

Abra o [índice das fichas](trechos-em-pesquisa.html) e escolha o caso pelo bairro ou pelo nome da via. Estes casos já têm um ponto de partida para a próxima consulta.

| Caso | O que já está documentado | O que conferir |
| --- | --- | --- |
| [Praça III, Praça A e Praça 08 de Março](trechos-em-pesquisa.html#praca-oito-de-marco) | A Lei nº 2.154/2005 liga Praça III a Praça 08 de Março. O CEP 75650-060 é da ficha postal da Praça III. O IBGE localiza duas faces chamadas Praça 03 perto da confluência descrita pela lei da Praça A. | Procurar uma planta ou ficha pública que ligue Praça III e Praça A ao mesmo terreno antes de reunir os históricos. |
| [Avenida Dante Costa e antiga Beira Lago](comparacao-orla.html#dante-jardim-venezuela) | O acervo já vincula a antiga Beira Lago ao trecho do Centro, CEP 75650-140. O Jardim Venezuela tem a ficha postal 75650-161 e uma referência municipal ao corredor junto ao lago. | Localizar as faces atendidas pelo 75650-161 e conferir se elas integram o trecho descrito na lei de 2004. |
| [Avenida Darcy Chaves](faces-da-orla.html) | O trecho da lei está vinculado à ficha do Portal do Lago, CEP 75656-022. Há referências de Jardim Romano no IBGE e fichas postais para Jardim Romano e Jardim Maria Estela. | Delimitar as faces dos CEPs 75656-052 e 75656-000. Procurar a planta de aprovação para comparar os perímetros de Jardim Maria Estela e Portal do Lago. |
| [Rua 14 do Jardim América](trechos-em-pesquisa.html#jardim-america-rua-14) | As leis citam Rua 14, a escola localiza o cruzamento com a Rua 1 e os Correios registram Heitor de Bastos e Fábio Tavares em fichas distintas. | Identificar quais quadras correspondem a 75650-298 e 75650-295 antes de atribuir uma substituição ou reunir fichas. |
| [Carmem Lúcia](trechos-em-pesquisa.html#carmem-lucia) | As listas antigas indicam 75652-346 para a FC-3 e 75652-342 para a Rua Rodrigo Freitas de Moraes. O IBGE localiza os eixos próximos. | Procurar a planta de aprovação ou o Decreto nº 569/2005 e conferir as testadas da quadra A-2. |
| [Rua FC-05 e Rua BV-1](trechos-em-pesquisa.html#fc-05-bv-1) | A Lei nº 4.113/2025 identifica a destinação pública e a Base de Faces localiza o encontro das vias. | Buscar uma planta pública da área afetada para posicionar o prolongamento em relação ao 75652-486. |

## Registrar uma nova conferência

1. Abra a ficha existente. Anote a lei, o artigo, a página e a referência geográfica. Prefira o PDF assinado da Prefeitura e inclua a ficha do portal quando disponível.
2. Identifique a fonte de cada observação. Use as edições oficiais da lista municipal e as consultas dos Correios para os dados postais. Use planta, IBGE, Google Maps ou Street View para localizar referências físicas. Registre a data da imagem ou da consulta quando estiver disponível.
3. Atualize a ficha com a evidência e a conclusão. Use **Vínculo comprovado** quando a documentação ligar o nome, o bairro, o CEP e o trecho. Use **Referência localizada** quando a evidência situar a rua ou a quadra e deixar o limite postal em aberto. Use **Em aberto** para a hipótese e indique o documento que ajudaria a resolver. Atribua cada conclusão ao trecho que a fonte efetivamente cobre.
4. Inclua apenas as informações públicas necessárias à pesquisa. Use links para fontes e panoramas. Imagens do caderno devem mostrar apenas referências cartográficas pertinentes. Preserve registros do cartório, anexos privados, endereços residenciais, conferências locais e bancos de trabalho no computador de origem.
5. Quando houver comprovação de um vínculo que ainda falta no buscador, registre a mudança no catálogo ou na fonte aplicável e siga a reprodução e a validação do acervo. Para uma atualização da pesquisa, altere a ficha do caderno e confira a navegação, os recortes e as referências. Publique na `main` as atualizações verificadas que possam ser compartilhadas, sejam elas novas evidências no caderno ou vínculos comprovados no buscador. [Procedimento do acervo](../AGENTS.md) · [Roteiro de pesquisa](../PESQUISA.md)
