# Persistência TP3 - API com Dados Abertos (TDI)

Trabalho Prático 3 da disciplina **QXD0099 - Desenvolvimento de Software para Persistência** (UFC Quixadá), Prof. Francisco Victor da Silva Pinheiro.

API RESTful construída com **FastAPI** e **MongoDB (PyMongo)** sobre dados abertos do INEP: a **Taxa de Distorção Idade-Série (TDI)** por município, do Censo da Educação Básica 2025.

---

## Sumário

1. [Sobre os dados](#1-sobre-os-dados)
2. [Tecnologias e organização do projeto](#2-tecnologias-e-organização-do-projeto)
3. [Instalação, configuração e execução](#3-instalação-configuração-e-execução)
4. [Modelagem no MongoDB](#4-modelagem-no-mongodb)
5. [Limpeza e importação dos dados](#5-limpeza-e-importação-dos-dados)
6. [Endpoints da API](#6-endpoints-da-api)
7. [Exemplos de consultas e resultados](#7-exemplos-de-consultas-e-resultados)
8. [Logs e tratamento de erros](#8-logs-e-tratamento-de-erros)
9. [Análises e gráficos](#9-análises-e-gráficos)
10. [Limitações](#10-limitações)

---

## 1. Sobre os dados

**Fonte:** Portal Brasileiro de Dados Abertos, conjunto *"Inep: Indicador Educacional da Educação Básica - Taxa de Distorção Idade-Série"*:
<https://dados.gov.br/dataset/inep-indicador-educacional-da-educacao-basica-taxa-de-distorcao-idade-serie>

**Instituição responsável:** INEP (Instituto Nacional de Estudos e Pesquisas Educacionais Anísio Teixeira).

**O que é a TDI:** a proporção de alunos com dois anos ou mais de atraso escolar em relação à idade esperada para a série. É expressa em porcentagem, de 0 a 100. Quanto maior a taxa, mais alunos estão atrasados.

**Arquivo usado:** `data/TDI_MUNICIPIOS_2025.xlsx`, aba `MUNICIPIO`.

| Característica | Valor |
|---|---|
| Linhas de dados | 65.608 |
| Municípios (códigos IBGE) | 5.571 |
| UFs / regiões | 27 / 5 |
| Linhas por município | de 6 a 18 (uma por combinação de Localização e Dependência Administrativa) |
| Localização | Total, Urbana, Rural |
| Dependência Administrativa | Total, Pública, Federal, Estadual, Municipal, Privada |
| Taxas | Ensino Fundamental (total, anos iniciais, anos finais, 1º ao 9º ano) e Ensino Médio (total, 1ª a 4ª série) |

O repositório também traz `data/TDI_MUNICIPIOS_2024.xlsx`, que **não é importado** nesta versão (veja [Limitações](#10-limitações)).

---

## 2. Tecnologias e organização do projeto

| Tecnologia | Uso |
|---|---|
| Python | Linguagem do projeto |
| FastAPI e Uvicorn | API RESTful e documentação interativa (`/docs`) |
| Pydantic | Validação das entradas e dos tipos |
| MongoDB e PyMongo | Banco de dados e acesso a ele |
| pandas e openpyxl | Leitura e limpeza da planilha |
| python-dotenv | Leitura das variáveis de ambiente (`.env`) |
| matplotlib | Gráficos do módulo de análises |

```
.
├── app/
│   ├── main.py                    # cria a API, registra rotas, handlers de erro e log de requisições
│   ├── database.py                # conexão com o MongoDB (testa com ping ao iniciar)
│   ├── erros.py                   # tratamento global de erros (503, 409, 500)
│   ├── logging_config.py          # configuração dos logs (arquivo logs/api.log)
│   ├── analises.py                # lógica das análises estatísticas (agregações)
│   ├── models/
│   │   └── schemas.py             # modelos Pydantic de entrada e de resposta
│   ├── routers/
│   │   ├── principais.py          # CRUD de regiões, UFs e municípios
│   │   ├── taxas_comparativos.py  # CRUD de taxas_tdi e comparativos
│   │   ├── consultas.py           # filtros e operadores do MongoDB
│   │   ├── agregacoes.py          # pipelines com $match, $group, $sort, $project
│   │   ├── relacionamentos.py     # consultas com $lookup
│   │   ├── estatisticas.py        # contagens, média, mínimo e máximo
│   │   └── analises.py            # rotas das análises, gráficos e relatórios
│   └── services/
│       └── graficos_relatorios.py # gráficos PNG (matplotlib) e relatórios em Markdown
├── scripts/
│   └── importar_dados.py          # extração, limpeza, transformação e importação
├── data/                          # planilhas do INEP
├── requirements.txt
├── .env.example
└── README.md
```

---

## 3. Instalação, configuração e execução

### Pré-requisitos

- Python 3.11 ou superior
- MongoDB em execução na máquina (porta padrão 27017)

Versões em que o projeto foi verificado: Python 3.12, MongoDB 8.3.7, fastapi 0.167.0, uvicorn 0.56.0, pydantic 2.14.4, pymongo 4.20.2, pandas 3.1.2 e matplotlib 3.11.2.

### Passo a passo

```bash
# 1. Clonar o repositório
git clone https://github.com/DanielAlmeid0/Persist-ncia-TP3-.git
cd Persist-ncia-TP3-

# 2. Criar e ativar o ambiente virtual
python -m venv venv
source venv/bin/activate        # Linux/macOS
venv\Scripts\activate           # Windows

# 3. Instalar as dependências
pip install -r requirements.txt

# 4. Criar o arquivo de configuração
cp .env.example .env            # Windows: copy .env.example .env
```

O arquivo `.env` precisa ter:

```
MONGODB_URI=mongodb://localhost:27017/
MONGODB_DB=tp3_tdi
```

O `.env` não vai para o GitHub (está no `.gitignore`). Só o `.env.example` é versionado.

### Importar os dados

Com o MongoDB ligado, na raiz do projeto:

```bash
python -m scripts.importar_dados
```

A importação leva cerca de meio minuto. Ao final, o banco terá **5 regiões, 27 UFs, 5.571 municípios e 65.608 taxas**. Ela pode ser executada de novo sem duplicar nada (o resultado é sempre o mesmo).

Opções:

| Opção | O que faz |
|---|---|
| `--preview` | Lê, valida e prepara os dados, mas **não grava** no MongoDB |
| `--arquivo CAMINHO` | Usa outra planilha no lugar de `data/TDI_MUNICIPIOS_2025.xlsx` |

### Iniciar a API

```bash
uvicorn app.main:app --reload
```

Abra a documentação interativa em **<http://127.0.0.1:8000/docs>**. Todos os endpoints podem ser executados por lá, com o botão *Try it out*.

### Como testar

1. Importe os dados (passo acima).
2. Abra `/docs` e execute `GET /estatisticas/contagens`. O resultado esperado é 5 regiões, 27 UFs, 5.571 municípios, 65.608 taxas e `"consistente": true`.
3. Teste as consultas da [seção 7](#7-exemplos-de-consultas-e-resultados).
4. Se o MongoDB não estiver ligado, a API **não inicia** e mostra: *"Não foi possível conectar ao MongoDB. Verifique se o servidor está ativo e se a MONGODB_URI está correta."*

---

## 4. Modelagem no MongoDB

O banco `tp3_tdi` tem **5 coleções**, cada uma com documentos de pelo menos 8 atributos de nível superior (sem contar o `_id` automático).

### 4.1 Coleções e atributos

**`regioes`** (5 documentos, 8 atributos)

| Atributo | Descrição |
|---|---|
| `codigo` | Código da região (1 Norte, 2 Nordeste, 3 Sudeste, 4 Sul, 5 Centro-Oeste) |
| `nome` | Nome da região |
| `quantidade_ufs` | Calculado: UFs da região |
| `quantidade_municipios` | Calculado: municípios da região |
| `quantidade_registros_tdi` | Calculado: registros de taxas da região |
| `anos_disponiveis` | Calculado: anos importados |
| `criado_em`, `atualizado_em` | Auditoria |

**`ufs`** (27 documentos, 9 atributos)

| Atributo | Descrição |
|---|---|
| `codigo_ibge` | Código da UF, texto de 2 dígitos (ex.: `"23"`) |
| `sigla`, `nome` | Sigla e nome da UF |
| `regiao_codigo` | **Referência** a `regioes.codigo` |
| `quantidade_municipios`, `quantidade_registros_tdi`, `anos_disponiveis` | Calculados |
| `criado_em`, `atualizado_em` | Auditoria |

**`municipios`** (5.571 documentos, 9 atributos)

| Atributo | Descrição |
|---|---|
| `codigo_ibge` | Código IBGE de 7 dígitos (número). **É a chave do município** |
| `nome` | Nome do município |
| `uf_codigo_ibge` | **Referência** a `ufs.codigo_ibge` |
| `uf_sigla`, `regiao_nome` | Repetidos de propósito, para facilitar filtros sem precisar de `$lookup` |
| `quantidade_registros_tdi`, `anos_disponiveis` | Calculados |
| `criado_em`, `atualizado_em` | Auditoria |

**`taxas_tdi`** (65.608 documentos, 9 atributos)

| Atributo | Descrição |
|---|---|
| `municipio_codigo_ibge` | **Referência** a `municipios.codigo_ibge` |
| `ano_referencia` | Ano do indicador |
| `localizacao` | Total, Urbana ou Rural |
| `dependencia_administrativa` | Total, Pública, Federal, Estadual, Municipal ou Privada |
| `ensino_fundamental` | **Embutido**: `total`, `anos_iniciais`, `anos_finais`, `ano_1` a `ano_9` |
| `ensino_medio` | **Embutido**: `total`, `serie_1` a `serie_4` |
| `fonte` | **Embutido**: `orgao`, `arquivo`, `url` |
| `importado_em`, `atualizado_em` | Auditoria |

**`comparativos`** (criada pelos usuários pela API, 10 atributos)

| Atributo | Descrição |
|---|---|
| `nome`, `descricao` | Identificação do comparativo |
| `municipios_codigos` | Lista de `codigo_ibge` dos municípios comparados |
| `ano_inicio`, `ano_fim` | Período de referência |
| `localizacao`, `dependencia_administrativa` | Recorte escolhido (uma única combinação) |
| `indicador` | `fundamental_total`, `anos_iniciais`, `anos_finais` ou `medio_total` |
| `criado_em`, `atualizado_em` | Datas reais de criação e atualização pelo CRUD |

Exemplo de documento de `taxas_tdi`:

```json
{
  "municipio_codigo_ibge": 1100015,
  "ano_referencia": 2025,
  "localizacao": "Total",
  "dependencia_administrativa": "Total",
  "ensino_fundamental": { "total": 10.9, "anos_iniciais": 8.5, "ano_1": 0.0 },
  "ensino_medio": { "total": 7.2, "serie_1": 6.0 },
  "fonte": { "orgao": "INEP", "arquivo": "TDI_MUNICIPIOS_2025.xlsx", "url": "..." },
  "importado_em": "2026-12-10T21:45:08Z",
  "atualizado_em": "2026-12-10T21:45:08Z"
}
```

> Os valores acima são ilustrativos; a estrutura é a real. Taxas sem dado ficam **ausentes** do documento (nunca viram 0).

### 4.2 Relacionamentos

```mermaid
erDiagram
    REGIOES ||--o{ UFS : possui
    UFS ||--o{ MUNICIPIOS : possui
    MUNICIPIOS ||--o{ TAXAS_TDI : apresenta
    MUNICIPIOS }o--o{ COMPARATIVOS : participa
```

| Relação | Tipo | Como é representada |
|---|---|---|
| Região e UFs | 1:N | `ufs.regiao_codigo` aponta para `regioes.codigo` (referência) |
| UF e municípios | 1:N | `municipios.uf_codigo_ibge` aponta para `ufs.codigo_ibge` (referência) |
| Município e taxas | 1:N | `taxas_tdi.municipio_codigo_ibge` aponta para `municipios.codigo_ibge` (referência) |
| Comparativos e municípios | N:N | `comparativos.municipios_codigos` guarda uma lista de códigos (referência) |
| Taxa e etapas de ensino | embedding | `ensino_fundamental`, `ensino_medio` e `fonte` ficam dentro do documento da taxa |

### 4.3 Justificativa das decisões

- **Referência para município e taxas (1:N).** Cada município tem de 6 a 18 combinações de localização e dependência. Embutir todas no município deixaria o documento grande e difícil de filtrar por ano, localização e dependência. Em documentos separados, as agregações filtram direto na coleção `taxas_tdi`.
- **Referência para UF e município.** São mais de 5 mil municípios, que não cabem de forma útil dentro de um documento de UF.
- **Embedding das etapas de ensino.** Fundamental, Médio e fonte são sempre lidos junto com a linha de taxas e nunca sozinhos, então embutir evita um `$lookup` desnecessário.
- **Referência para o N:N.** Um município aparece em vários comparativos. Copiar nome ou taxas dentro do comparativo ficaria desatualizado.
- **Código IBGE como chave, nunca o nome.** São 5.298 nomes para 5.571 códigos: o nome do município não é único. Os códigos de UF e de região são derivados do código do município (os 2 primeiros dígitos são a UF; o primeiro dígito, a região). Os nomes das UFs e das regiões vêm de dicionários escritos no script de importação, pois não estão na planilha.
- **Sem relacionamento 1:1 artificial.** O enunciado permite justificar pelo menos dois tipos distintos quando os dados não comportam os três. A modelagem usa 1:N e N:N.
- **Campos repetidos de propósito** (`uf_sigla` e `regiao_nome` em `municipios`): evitam `$lookup` em filtros muito comuns. O custo é manter a cópia coerente.
- **Campos calculados e de auditoria.** `quantidade_*` e `anos_disponiveis` são recalculados pela importação e a cada criação ou remoção de documentos; `GET /estatisticas/contagens` confere essa consistência. O enunciado não esclarece se campos calculados e de auditoria contam como atributos, então o README informa quais são quais.
- **Datas.** Como a planilha só tem o ano 2025, a consulta por intervalo de datas usa `comparativos.criado_em`, que é uma data real gerada pelo CRUD.

### 4.4 Índices

| Coleção | Índice | Para quê |
|---|---|---|
| `regioes` | `codigo` (único) | Impedir região repetida |
| `ufs` | `codigo_ibge` (único) | Impedir UF repetida |
| `municipios` | `codigo_ibge` (único) | Impedir município repetido e acelerar buscas por código |
| `taxas_tdi` | `municipio_codigo_ibge` + `ano_referencia` + `localizacao` + `dependencia_administrativa` (único) | Impedir a mesma linha duplicada e acelerar `$lookup` |
| `taxas_tdi` | `ano_referencia`, `localizacao`, `dependencia_administrativa` | Acelerar os `$match` das agregações |
| `comparativos` | `criado_em` | Consulta por intervalo de datas |

---

## 5. Limpeza e importação dos dados

O script `scripts/importar_dados.py` faz a extração, a limpeza e a transformação, e grava com `insert_many` e `ReplaceOne`. Tratamentos:

1. **Linhas de rodapé.** As duas últimas linhas da planilha não são dados (uma vazia e outra com a frase da fonte). São descartadas por não terem código IBGE.
2. **Tipos.** `Cod.IBGE` e `Ano` chegam como decimal (`1100015.0`) e são convertidos para inteiro.
3. **Espaços.** O cabeçalho `'Região '` e os textos têm espaços sobrando e são limpos.
4. **Célula vazia não é zero.** Vazio significa "sem dado" para aquela combinação: o campo é omitido. O valor 0 é uma taxa real e é mantido. Na coluna Total do Ensino Fundamental, por exemplo, há 5.443 vazios e 2.153 zeros reais. A explicação provável para os vazios é a ausência de matrículas naquela etapa, rede ou local, mas isso é uma dedução nossa, não uma nota oficial do INEP.
5. **Linhas "Total" já agregam as outras.** Localização Total inclui Urbana e Rural, e Dependência Total inclui as demais. Somar ou tirar média de todas as linhas contaria o mesmo aluno mais de uma vez, então **toda agregação fixa uma única combinação** (por padrão, Total e Total).
6. **Sem número de matrículas.** O arquivo não traz matrículas, então toda média entre municípios é **média simples**, sem ponderar. As respostas da API trazem essa observação.
7. **Validações.** O script confere o ano esperado e a estrutura antes de gravar. Reimportar apaga e recria os dados das quatro coleções geográficas e de taxas; os comparativos criados pelos usuários não são tocados.

---

## 6. Endpoints da API

Todos aparecem em `/docs`. Listagens aceitam `ordenar_por`, `ordem` (`asc` ou `desc`), `pular` e `limite` (máximo 1.000).

| Grupo | Rotas |
|---|---|
| Geral | `GET /` |
| Regiões | `GET`, `POST /regioes` · `GET`, `PUT`, `PATCH`, `DELETE /regioes/{id}` |
| UFs | `POST /ufs` · `GET`, `PUT`, `PATCH`, `DELETE /ufs/{id}` |
| Municípios | `GET`, `POST /municipios` · `GET`, `PUT`, `PATCH`, `DELETE /municipios/{id}` |
| Taxas TDI | `GET`, `POST /taxas-tdi` · `POST`, `DELETE /taxas-tdi/lote` · `GET`, `PUT`, `PATCH`, `DELETE /taxas-tdi/{id}` |
| Comparativos | `GET`, `POST /comparativos` · `GET`, `PUT`, `PATCH`, `DELETE /comparativos/{id}` |
| Consultas (filtros e operadores) | `GET /consultas/municipios` · `/consultas/taxas` · `/consultas/comparativos` · `/consultas/comparativos/por-data` |
| Agregações | `GET /agregacoes/media-por-regiao` · `/media-por-uf` · `/ranking-municipios` · `/urbana-rural` · `/publica-privada` |
| Relacionamentos (`$lookup`) | `GET /relacionamentos/municipios/{codigo_ibge}` · `/relacionamentos/comparativos/{id}` |
| Estatísticas | `GET /estatisticas/contagens` · `/estatisticas/indicador` · `/estatisticas/municipios-por-uf` |
| Análises | `GET /analises` · `/analises/{id}` · `/analises/{id}/grafico` · `/analises/{id}/relatorio` |

Operações de persistência usadas: `insert_one`, `insert_many`, `find`, `find_one`, `update_one`, `update_many`, `delete_one`, `delete_many`. Operadores: `$gt`, `$gte`, `$lt`, `$lte`, `$ne`, `$in`, `$and`, `$or`, `$regex`. Agregações: `$match`, `$group`, `$sort`, `$project`, `$lookup`, `$sum`, `$avg`, `$min`, `$max`.

---

## 7. Exemplos de consultas e resultados

Resultados obtidos executando a API com os dados importados de `TDI_MUNICIPIOS_2025.xlsx`.

### 7.1 Paginação e ordenação (`sort`, `skip`, `limit`)

```
GET /municipios?ordenar_por=nome&ordem=asc&pular=5560&limite=20
```
Resultado: **11 municípios** (5.571 no total, menos os 5.560 pulados).

### 7.2 Busca textual (`$regex`)

```
GET /consultas/municipios?nome=quix&limite=50
```
Resultado: **7 municípios**: Quixaba (PB), Quixaba (PE), Quixabeira (BA), Quixadá (CE), Quixelô (CE), Quixeramobim (CE) e Quixeré (CE). Repare que "Quixaba" aparece em duas UFs, por isso a chave é o código IBGE.

### 7.3 Lista de valores (`$in`) e condições combinadas (`$and`)

```
GET /consultas/municipios?ufs=CE&ufs=PE&limite=500
```
Resultado: **369 municípios** (184 do Ceará e 185 de Pernambuco).

```
GET /consultas/municipios?regiao=Sul&nome=bom&limite=100
```
Resultado: **14 municípios** do Sul com "bom" no nome.

### 7.4 Operadores de comparação (`$gt`, `$gte`, `$lt`, `$lte`, `$ne`)

```
GET /consultas/taxas?indicador=fundamental_total&maior_que=40&localizacao=Total&dependencia_administrativa=Total
```
Resultado: **2 municípios**, ambos no Pará:

```json
[
  {"codigo_ibge": 1505809, "nome": "Portel", "uf_sigla": "PA", "ano_referencia": 2025,
   "localizacao": "Total", "dependencia_administrativa": "Total",
   "indicador": "fundamental_total", "valor": 44.1},
  {"codigo_ibge": 1505908, "nome": "Porto de Moz", "uf_sigla": "PA", "ano_referencia": 2025,
   "localizacao": "Total", "dependencia_administrativa": "Total",
   "indicador": "fundamental_total", "valor": 43.2}
]
```

Os parâmetros `maior_ou_igual`, `menor_que`, `menor_ou_igual`, `dependencia_diferente_de` e `excluir_uf` usam `$gte`, `$lt`, `$lte`, `$ne` e `$nin`.

### 7.5 Ranking (`$match`, `$sort`, `$project`)

```
GET /agregacoes/ranking-municipios?ordem=maiores&limite=3
```
Resultado:

| Posição | Município | UF | Taxa (Fundamental, Total/Total) |
|---|---|---|---|
| 1 | Portel | PA | 44,1% |
| 2 | Porto de Moz | PA | 43,2% |
| 3 | Anajás | PA | 39,9% |

### 7.6 Média por UF (`$match`, `$group`, `$sort`)

```
GET /agregacoes/media-por-uf
```
Resultado (as 3 UFs com maior média, Fundamental, Total/Total, média simples entre municípios):

```json
[
  {"codigo": "16", "nome": "Amapá", "sigla": "AP", "media": 25.63, "minimo": 16.4, "maximo": 35.5, "quantidade_municipios": 16},
  {"codigo": "12", "nome": "Acre",  "sigla": "AC", "media": 22.27, "minimo": 11.8, "maximo": 35.8, "quantidade_municipios": 22},
  {"codigo": "15", "nome": "Pará",  "sigla": "PA", "media": 20.76, "minimo": 6.3,  "maximo": 44.1, "quantidade_municipios": 144}
]
```

Para comparação: Ceará **3,08%** e São Paulo **3,81%**.

### 7.7 Junção entre coleções (`$lookup`)

```
GET /relacionamentos/municipios/2311306
```
Resultado: o município **Quixadá** com sua UF, sua região e suas **16 taxas**:

```json
{
  "codigo_ibge": 2311306,
  "nome": "Quixadá",
  "uf": {"codigo_ibge": "23", "sigla": "CE", "nome": "Ceará"},
  "regiao": {"codigo": 2, "nome": "Nordeste"},
  "quantidade_registros_tdi": 16,
  "anos_disponiveis": [2025],
  "taxas": [
    {"ano_referencia": 2025, "localizacao": "Rural", "dependencia_administrativa": "Estadual",
     "ensino_fundamental": {},
     "ensino_medio": {"total": 12.0, "serie_1": 7.9, "serie_2": 12.3, "serie_3": 16.5}},
    "... (mais 15)"
  ]
}
```

O `ensino_fundamental` vazio mostra que não há taxa dessa rede no Fundamental naquele município: o campo foi **omitido**, e não preenchido com zero.

### 7.8 Estatísticas simples (contagem, média, mínimo, máximo)

```
GET /estatisticas/indicador
```
Resultado (Fundamental, Total/Total): **5.571 municípios**, média **9,59%**, mínimo **0,0%** (8 municípios) e máximo **44,1%** (Portel, PA).

### 7.9 Consulta por intervalo de datas

```
GET /consultas/comparativos/por-data?data_inicial=2026-12-01&data_final=2026-12-31
```
Retorna os comparativos cujo `criado_em` está no intervalo. Se a data inicial for maior que a final, a API responde 422 com a mensagem "A data inicial não pode ser maior que a data final."

### 7.10 CRUD de comparativos

`POST /comparativos` com o corpo:

```json
{
  "nome": "Norte x Centro-Oeste",
  "descricao": "Alta Floresta D'Oeste e Brasília",
  "municipios_codigos": [1100015, 5300108],
  "ano_inicio": 2025,
  "ano_fim": 2025,
  "localizacao": "Total",
  "dependencia_administrativa": "Total",
  "indicador": "fundamental_total"
}
```
Resultado: **201 Created** com o documento criado (inclui `_id`, `criado_em` e `atualizado_em`). Em seguida: `GET /comparativos/{id}` (200), `PATCH /comparativos/{id}` com `{"nome": "Novo nome"}` (200), `PUT` (200) e `DELETE` (204).

---

## 8. Logs e tratamento de erros

**Logs.** Toda requisição é registrada em `logs/api.log` com método, caminho, código de resposta e tempo em milissegundos (nível INFO para sucesso, WARNING para 4xx e ERROR para 5xx). A importação também registra o andamento no terminal. A pasta `logs/` não é versionada.

**Validação.** Os modelos Pydantic validam os dados de entrada (tipos, tamanhos, percentuais entre 0 e 100, código IBGE com 7 dígitos, anos coerentes). O identificador `{id}` é validado como ObjectId **antes** de consultar o MongoDB.

| Situação | Código | Mensagem |
|---|---|---|
| ObjectId inválido | 400 | "ObjectId inválido." |
| Documento não encontrado | 404 | "Documento não encontrado." |
| Município ou UF informado não existe | 404 | "UF informada não existe." |
| Registro duplicado | 409 | "Já existe um município com esse código IBGE." |
| Apagar quem tem registros vinculados | 409 | "Não é possível excluir um município que possui taxas TDI." |
| Dados inválidos | 422 | Detalhes do campo com problema |
| Comparativo com município inexistente | 422 | "Municípios inexistentes: [9999999]" |
| Banco de dados fora do ar | 503 | "O banco de dados está indisponível no momento. Tente novamente em instantes." |
| Erro inesperado | 500 | "Ocorreu um erro interno. Tente novamente mais tarde." |

---

## 9. Análises e gráficos

O módulo de análises responde perguntas sobre os dados usando agregações do MongoDB. `GET /analises` lista as disponíveis:

| Id | Pergunta |
|---|---|
| `regioes` | Qual região tem a maior distorção idade-série? |
| `ufs` | Quais UFs têm as maiores e as menores distorções? |
| `urbana-rural` | A distorção é maior na zona rural ou na urbana? |
| `publica-privada` | A rede privada tem menos distorção que a pública? |
| `series` | Como a distorção varia do 1º ano do fundamental ao ensino médio? |
| `maiores-menores` | Quais municípios têm as maiores e as menores distorções? |

Para cada análise: `GET /analises/{id}` (dados), `GET /analises/{id}/grafico` (imagem PNG) e `GET /analises/{id}/relatorio` (relatório em Markdown). Com `salvar_em_pasta=true`, o gráfico também é salvo em `relatorios/graficos/`.

**Exemplo** (`/analises/regioes/relatorio`): a região **Norte** tem a maior taxa média do Ensino Fundamental (**15,54%**), 5,95 pontos percentuais acima da média nacional (**9,59%**). A menor é a região **Sudeste** (**5,88%**). A ordem completa é Norte, Nordeste (12,72%), Sul (8,37%), Centro-Oeste (8,20%) e Sudeste.

O parâmetro `tipo=tendencia` gera um gráfico de evolução no tempo, mas só funciona com mais de um ano importado. Com apenas 2025, a API responde 400 explicando isso.

---

## 10. Limitações

- **Só o ano 2025 é importado.** Por isso não há análise de tendência ao longo do tempo. A planilha de 2024 está em `data/`, mas tem outro layout (linhas de título antes dos dados e `--` no lugar de células vazias) e ainda não é lida pelo script. O código já está preparado para gráficos de tendência quando houver mais de um ano.
- **Médias simples.** A planilha não traz o número de matrículas. Toda média entre municípios trata um município pequeno e um grande com o mesmo peso. Isso é informado nas respostas da API e nos relatórios.
- **Células vazias.** Significam "sem dado". A explicação provável é a ausência de matrículas naquela etapa, rede ou local, mas não há nota oficial do INEP confirmando isso.
- **Campos calculados e de auditoria.** Fazem parte dos 8 atributos mínimos de algumas coleções; veja a seção 4.3.

<!-- Se o professor exigir declaração de uso de ferramentas de IA, incluí-la aqui. -->
