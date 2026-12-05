# Gateway

[English](SKILL.md) · **Português**

> Tradução para leitura. O agente carrega a versão em inglês, que é a referência: se as duas divergirem, vale o inglês.

**Quando usar:** ao escrever ou alterar o gateway Python do cratedeck (gateway/): um endpoint novo da API, uma pergunta feita ao CrateDB, a configuração dos clusters, o tratamento de erros, os headers de segurança, ou os testes do gateway. FastAPI e o cliente oficial crate, Python 3.15, uv.

O gateway é a única coisa com quem o navegador fala, e a única que fala
com o CrateDB (`SECURITY.md`, "Design rules for the app"). Ele serve o
build do frontend e uma API JSON pequena em `/api`. Python 3.15, FastAPI,
o cliente oficial `crate`; dependências em `gateway/uv.lock`.

## Estrutura

| Arquivo | Contém |
| --- | --- |
| `src/cratedeck_gateway/config.py` | a configuração TOML: `[[clusters]]` com `id`, `label`, `url`; a validação |
| `src/cratedeck_gateway/cratedb.py` | toda pergunta feita ao CrateDB, uma função cada, e os erros `Unreachable` e `Refused` |
| `src/cratedeck_gateway/app.py` | `create_app()`: as rotas, os headers de segurança, os arquivos estáticos |
| `src/cratedeck_gateway/__main__.py` | a linha de comando: `--config`, `--host`, `--port` |
| `tests/` | um módulo de teste por módulo de código |
| `cratedeck.dev.toml` | o cluster de desenvolvimento (`make cluster`) |

## Clusters

- O navegador nomeia um cluster pelo `id`; o gateway o procura na
  configuração. Um endpoint nunca aceita um endereço, host ou URL vindo de
  uma requisição: isso deixaria qualquer página fazer o gateway alcançar
  qualquer host (SSRF).
- O `config.py` recusa o que não consegue usar, com o motivo e o lugar:
  chaves desconhecidas, id duplicado, URL que não seja `http(s)://host:porta`,
  URL com credenciais. Um setting novo é uma chave conhecida nova, validada,
  com um teste que recusa os valores ruins.
- A API nunca devolve a `url` de um cluster.

## Perguntando ao CrateDB

Toda pergunta é uma função no `cratedb.py`: recebe a URL do cluster e um
`connect` que os testes podem substituir (por padrão `open_connection`),
abre uma conexão, fecha no `finally`, mapeia os erros do cliente, e
devolve uma dataclass congelada, nunca as linhas do cliente. O
`cluster_info` é o modelo; uma pergunta nova o segue:

```python
def tables(url: str, schema: str, connect: Callable[..., Any] = open_connection) -> tuple[Table, ...]:
    try:
        connection = connect(url, timeout=DEFAULT_TIMEOUT)
        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT table_name, number_of_shards FROM information_schema.tables "
                "WHERE table_schema = ? ORDER BY table_name LIMIT 1000",
                (schema,),
            )
            rows = cursor.fetchall()
        finally:
            connection.close()
    except exceptions.ConnectionError as error:
        raise Unreachable(str(error)) from error
    except exceptions.Error as error:
        if isinstance(error.__cause__, RedirectRefused):
            raise Unreachable(str(error.__cause__)) from error
        raise Refused(getattr(error, "message", None) or NO_MESSAGE) from error
    return tuple(Table(name, shards) for name, shards in rows)
```

Quando chegar a segunda pergunta, leve o mapeamento para um helper em vez
de copiá-lo.

- **Valores vão por parâmetro**, com `?` e uma tupla. Nunca formate um
  valor dentro do comando, nem um que pareça seguro.
- **Identificadores vão entre aspas.** Um comando que precisa de um nome de
  schema, tabela, coluna ou usuário que o app leu (`SHOW CREATE TABLE`,
  `REFRESH TABLE`, `GRANT`) o põe entre aspas:
  `'"' + name.replace('"', '""') + '"'`, e `schema.tabela` como duas
  partes entre aspas. Crie o helper no `cratedb.py`, com testes (uma aspa
  dentro do nome, um ponto dentro do nome), na primeira vez que for
  preciso.
- **Erros:** `crate.client.exceptions.ConnectionError` vira `Unreachable`;
  qualquer outro `crate.client.exceptions.Error` vira `Refused`, levando só
  a `message` do CrateDB: o `str()` do erro carrega o trace do servidor, e
  nunca é enviado. Não capture nada mais amplo.
- **Sem redirecionamentos.** O cliente segue um 3xx para o host que o
  `Location` nomear, credenciais junto. O `open_connection` usa o
  `ConfiguredHostOnly`, que o recusa; um redirecionamento recusado é
  `Unreachable`. Nunca conecte direto com `crate_connect(url)`.
- **Uma resposta vazia** (nenhuma linha onde se espera uma) é um `Refused`
  com uma frase, não um `IndexError`.
- **Limitado:** uma pergunta que pode devolver muitas linhas tem `LIMIT` ou
  agrega no SQL; o gateway não pagina uma tabela em Python.
- Quais tabelas do sistema ler, e as peculiaridades delas: a skill
  `cratedb`.

## Endpoints

- As rotas ficam em `/api/`, dentro do `create_app()`, como `def` comum: o
  cliente `crate` bloqueia, e o FastAPI roda uma rota `def` no seu
  threadpool.
- A resposta é um modelo Pydantic (`response_model=`). Um erro é
  `error(status, code, message)`: `{"error": "<código>", "message":
  "<texto que a tela pode mostrar>"}`.

| Caso | Status | `error` |
| --- | --- | --- |
| id de cluster desconhecido | 404 | `unknown_cluster` |
| nenhum nó respondeu | 502 | `unreachable`; o motivo vai para o log, não para a resposta (ele cita o endereço) |
| o CrateDB respondeu com erro | 502 | `refused`; a mensagem é a do CrateDB |
| caminho `/api/` desconhecido | 404 | `not_found` |
| qualquer coisa inesperada | 500 | `internal`; o traceback vai para o log |

- Toda resposta recebe os `SECURITY_HEADERS`, um 500 inclusive (o
  middleware o responde, já que o 500 do próprio Starlette passa por fora
  dele); as de `/api/` recebem também
  `Cache-Control: no-store`. A CSP só permite esta origem: nenhuma mudança
  que precise de outra origem, de script inline ou de style inline.
- O `/docs`, o `/redoc` e o `/openapi.json` do FastAPI ficam desligados:
  eles carregam scripts de um CDN.

## Credenciais

Ainda não implementadas: autenticar num cluster é uma issue própria. Até
lá a configuração recusa uma chave `password` e uma URL com credenciais.
Quando chegar, as regras do `SECURITY.md` valem: nunca em log, nunca numa
URL, nunca gravadas onde o usuário não escolheu, nunca enviadas a nada
além daquele cluster.

## Testes

- O `create_app(clusters, static_dir, info)` e toda função do `cratedb.py`
  recebem seus colaboradores como argumentos. Os testes passam fakes;
  nenhum teste chega a um cluster real ou à rede.
- Os fakes levantam as exceções reais do cliente
  (`crate.client.exceptions.ConnectionError`, `ProgrammingError`), para que
  o que se teste seja o mapeamento para `Unreachable` e `Refused`.
- Todo endpoint tem o teste de sucesso e um para cada linha da tabela de
  erros acima. Uma mensagem do CrateDB que parece HTML é devolvida como
  dado JSON (`test_a_refusal_carries_cratedbs_message_as_data`).
- O `ruff` (com as regras de segurança, `S`) e o `mypy --strict` valem
  para os testes também. Uma supressão é o último recurso
  (`quality-gate`).

## Comandos

```bash
make dev-gateway                          # o gateway em 127.0.0.1:8080, contra o make cluster
uv --directory gateway run --locked pytest
uv --directory gateway add <pacote>==<versão>   # depois: make install, make audit
```

Uma dependência nova é uma versão com pelo menos sete dias (o
`exclude-newer` do `pyproject.toml` garante), e precisa de uma nota de
segurança e de uma revisão do `cybersec` (`AGENTS.md`, "Working here").
