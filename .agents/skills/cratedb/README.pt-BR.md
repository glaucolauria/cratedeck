# CrateDB

[English](SKILL.md) · **Português**

> Tradução para leitura. O agente carrega a versão em inglês, que é a referência: se as duas divergirem, vale o inglês.

**Quando usar:** ao desenhar uma tela do cratedeck ou uma pergunta do gateway a partir das tabelas do sistema do CrateDB (sys.*, information_schema), escolher o SQL por trás dela, os privilégios que ela exige, como ela se comporta entre versões do CrateDB e tamanhos de cluster, ou conferi-la contra o cluster de desenvolvimento.

O cratedeck mostra o que as próprias tabelas do CrateDB dizem. Uma tela
começa pela pergunta que responde, depois pela tabela do sistema que a
responde. Feito do zero (`AGENTS.md`, regra 8): os fatos vêm da
documentação do CrateDB e de consultas às tabelas, nunca do código de
outra UI de administração.

## De onde vêm os fatos

1. A referência da versão em questão:
   `https://cratedb.com/docs/crate/reference/en/<versão>/`, "Admin" e
   "Interfaces" para tabelas do sistema, privilégios e o endpoint HTTP.
2. As próprias tabelas, no cluster de desenvolvimento:

   ```sql
   SELECT column_name, data_type FROM information_schema.columns
   WHERE table_schema = 'sys' AND table_name = 'shards'
   ORDER BY ordinal_position
   ```

Quando as duas divergem, vale o cluster, e a versão vai para as notas da
tela.

## As tabelas

Conferidas contra o CrateDB 6.5.

| Pergunta | Tabela | Notas |
| --- | --- | --- |
| nome do cluster, master, settings | `sys.cluster` | uma linha |
| saúde geral | `sys.cluster_health` | uma linha: `health`, `missing_shards`, `underreplicated_shards`, `pending_tasks` |
| saúde por tabela ou partição | `sys.health` | `table_schema`, `table_name`, `partition_ident`, `health`; sem linha significa nada a relatar |
| nós: versão, heap, disco, carga | `sys.nodes` | `version['number']`, `heap`, `fs`, `load`, `os`, `roles`, `is_master` |
| shards e onde estão | `sys.shards` | **`schema_name`**, não `table_schema`; `primary`, `state`, `routing_state`, `num_docs`, `size`, `node['name']` |
| por que um shard não está alocado | `sys.allocations` | `explanation`, `decisions` |
| schemas, tabelas, colunas | `information_schema.tables`, `.columns` | `number_of_shards`; `number_of_replicas` é **texto** (`'1'`, `'0-1'`); `partitioned_by` |
| partições | `information_schema.table_partitions` | `values` é um objeto com os valores das colunas da partição: não dá para ordenar por ele |
| queries rodando e recentes | `sys.jobs`, `sys.jobs_log` | `stmt`, `username`, `started`, `ended`, `error` |
| estatísticas de queries | `sys.jobs_metrics` | por classificação e por nó |
| usuários, roles, privilégios | `sys.users`, `sys.roles`, `sys.privileges` | nunca selecione `sys.users.password` |
| repositórios e snapshots | `sys.repositories`, `sys.snapshots` | `state`, `failures`, `tables` |
| verificações que o cluster roda | `sys.checks`, `sys.node_checks` | `severity`, `passed`, `description` |
| sessões abertas | `sys.sessions` | `client_address`, `auth_user` |

A coluna de schema tem nomes diferentes entre as tabelas: `schema_name` no
`sys.shards`, `table_schema` no `sys.health`, no `sys.allocations`, no
`sys.segments` e no `information_schema`. Um join entre elas nomeia as
duas.

## Escrevendo a query

- **Agregue no CrateDB.** O `sys.shards` tem uma linha por cópia de shard:
  um cluster com milhares de partições devolve centenas de milhares de
  linhas. Agrupe e some no SQL; devolva uma linha por coisa que a tela
  mostra.
- **Limite toda lista** com `LIMIT`, e mostre que há mais quando houver. O
  `sys.jobs_log` e o `sys.operations_log` guardam até o tamanho
  configurado por nó.
- **Valores por parâmetro, identificadores entre aspas** (skill `gateway`).
  Um comando que o usuário escreve num console é enviado como escrito; um
  que o app monta, não.
- **Valores aninhados** são lidos com subscritos (`version['number']`,
  `node['name']`) e devolvidos como colunas simples, não como objetos
  inteiros que o frontend depois escava.
- **Atenção ao custo.** Uma tela que atualiza roda a sua query toda vez:
  prefira o `sys.cluster_health` a varrer o `sys.health`, contagens a
  linhas.

## Privilégios

Um usuário sem `DQL` numa tabela do sistema recebe um erro, não um
resultado vazio: o gateway o devolve como `refused` com a mensagem do
CrateDB, e a tela o mostra no lugar daquela parte. Para cada tela, anote
quais tabelas ela lê, para que a documentação diga o que um usuário
somente leitura do cratedeck precisa. Nunca recomende um superusuário
onde `DQL` em tabelas nomeadas basta (`SECURITY.md`, regra 5).

## Versões

- `SELECT DISTINCT version['number'] FROM sys.nodes` dá as versões no
  cluster; durante um rolling upgrade são duas.
- Quando uma coluna só existe em versões mais novas, pergunte ao
  `information_schema` se ela está lá em vez de comparar números de
  versão, e deixe a tela seguir sem ela.
- A faixa de versões do CrateDB que o cratedeck suporta ainda não foi
  decidida. Uma tela anota a versão mais antiga contra a qual foi
  conferida.

## Conferindo contra o cluster de desenvolvimento

O `make cluster` sobe dois nós com dados sintéticos
([docs/dev-cluster.pt-BR.md](../../../docs/dev-cluster.pt-BR.md)):
partições, réplicas, objetos, full-text, uma view. Teste a query ali antes
de escrever a função do gateway:

```bash
curl -s -H 'Content-Type: application/json' \
  -d '{"stmt": "SELECT table_name, sum(num_docs) FROM sys.shards WHERE primary GROUP BY 1"}' \
  http://127.0.0.1:4200/_sql
```

Um screenshot, uma issue ou uma fixture usa só os dados deste cluster
(`AGENTS.md`, "Public repository"). Uma fixture copia o formato de uma
resposta real deste cluster, nunca de um cluster que alguém opera.
