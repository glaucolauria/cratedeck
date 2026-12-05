# O cluster de desenvolvimento

[English](dev-cluster.md) · **Português**

Um cluster CrateDB local para desenvolver e testar o cratedeck: dois nós,
1 GiB de memória cada, e cinco tabelas de dados sintéticos que cobrem a
maior parte dos tipos de coluna, do sharding e do particionamento do
CrateDB. Tudo roda na sua máquina e só é acessível a partir dela.

## Requisitos

- Docker com Compose v2 (`docker compose version`), ou Podman com
  `podman compose`: `make cluster COMPOSE="podman compose"`.
- `python3` (3.9 ou posterior), para o seed. Nenhum pacote a instalar.
- Cerca de 2 GiB de memória livre.
- `vm.max_map_count` de pelo menos 262144 no host, ou o CrateDB se recusa
  a iniciar. `make cluster-up` verifica isso no Linux e no WSL. Para
  configurar até o próximo reboot:

  ```bash
  sudo sysctl -w vm.max_map_count=262144
  ```

  Para manter, adicione `vm.max_map_count=262144` a
  `/etc/sysctl.d/99-crate.conf` (no WSL, rode `sudo sysctl -w …` de novo
  depois de `wsl --shutdown`, ou adicione a um `[boot] command=` em
  `/etc/wsl.conf`). No macOS e no Windows com Docker Desktop, a configuração
  fica dentro da VM do próprio Docker.

## Uso

```bash
make cluster         # sobe os dois nós e popula
make cluster-seed    # apaga as tabelas de demonstração e popula de novo
make cluster-logs    # as últimas linhas de log dos nós
make cluster-down    # para; os dados ficam nos volumes
make cluster-reset   # para e apaga os dados
```

| O quê | Onde |
| --- | --- |
| Admin UI e endpoint HTTP do CrateDB, nó `crate01` | <http://127.0.0.1:4200> |
| O mesmo no nó `crate02` | <http://127.0.0.1:4201> |
| Protocolo PostgreSQL | `127.0.0.1:5432` (`crate01`), `127.0.0.1:5433` (`crate02`) |
| Usuário | `crate`, sem senha |

O seed espera até 180 segundos para os dois nós entrarem e o cluster ficar
verde, e diz por que quando desiste. Pode ser executado quantas vezes
quiser: cada execução apaga as tabelas de demonstração e as recria com as
mesmas linhas. Ele só faz isso num cluster chamado `cratedeck-dev`, o nome
que o `dev/compose.yaml` dá a ele: se outra coisa responder na porta 4200
(um CrateDB seu, um túnel), o seed não mexe nela e avisa. Suas opções,
`--cluster-name` entre elas: `python3 dev/seed.py --help`.

## O que tem nele

| Tabela | Linhas | Shards, réplicas | Mostra |
| --- | --- | --- | --- |
| `shop.customers` | 200 | 4, 1 | chave primária, `TEXT`, `BOOLEAN`, `BIGINT`, `IP` (v4 e v6), `TIMESTAMP WITH TIME ZONE`, `ARRAY(TEXT)`, um `OBJECT` strict com um `GEO_POINT` dentro |
| `shop.orders` | 1.000 | 6, `0-1` | chave composta roteada por `customer_id`, `SMALLINT`, `REAL`, `DOUBLE PRECISION`, `NUMERIC(12, 2)`, `TIMESTAMP WITHOUT TIME ZONE`, um `OBJECT` dynamic, um `ARRAY` de objetos |
| `iot.readings` | 2.400 | 2 por partição, 0 | particionada por mês via coluna gerada (6 partições), um `OBJECT` ignored |
| `geo.places` | 60 | 3, 1 | `GEO_POINT`, `GEO_SHAPE` (polígonos) |
| `docs.articles` | 40 | 2, 1 | índices full-text (o de uma coluna e um nomeado sobre duas), `FLOAT_VECTOR(4)` |

E uma view, `shop.order_totals`, sobre `shop.orders`.

Os dados são sintéticos e iguais em toda execução: nomes e lugares
inventados, e-mails nos domínios reservados `example.*`, e endereços IP das
faixas reservadas para documentação. Nunca carregue dados reais neste
cluster para um screenshot, uma issue ou um teste (`AGENTS.md`,
"Repositório público").

## Segurança

O cluster não tem autenticação: toda conexão é o superusuário, `crate`. Por
isso o `dev/compose.yaml` liga todas as portas a `127.0.0.1`, e um teste
(`tests/dev/test_dev_cluster.py`) falha se uma porta for publicada em
qualquer outro endereço. Não mude isso para acessá-lo de outra máquina.

O loopback mantém outras máquinas fora, não as páginas abertas no seu
próprio navegador: uma página que você visita pode enviar requisições para
`http://127.0.0.1:4200`, e o cluster as executaria como `crate`. Mantenha
nele apenas os dados sintéticos, e pare-o (`make cluster-down`) quando não
estiver usando.
