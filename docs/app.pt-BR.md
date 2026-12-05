# Rodando o app

[English](app.md) · **Português**

O cratedeck tem duas partes: um frontend React (`web/`) e um gateway Python
pequeno (`gateway/`) que o serve e fala com o CrateDB. O navegador só fala
com o gateway; o gateway só fala com os clusters listados na sua
configuração. Por isso nada muda no cluster: sem CORS, sem reinício.

```
navegador ──▶ gateway (127.0.0.1:8080) ──▶ clusters CrateDB do cratedeck.toml
               serve o build do web/
```

Hoje o app lista os clusters configurados com o nome e a versão do CrateDB
de cada um: a arquitetura funcionando de ponta a ponta, antes da primeira
funcionalidade.

## Requisitos

- [`uv`](https://docs.astral.sh/uv/). Ele baixa sozinho a versão do Python
  de `gateway/.python-version` (3.15).
- Node na versão de `web/.node-version`. O pnpm roda na versão que o
  `Makefile` fixa, via `npm exec`; nada é instalado globalmente.
- Um cluster com quem falar: `make cluster` sobe o de desenvolvimento
  ([dev-cluster.pt-BR.md](dev-cluster.pt-BR.md)).

## Uso

```bash
make install    # as dependências do gateway e do frontend, pelos lockfiles
make cluster    # o cluster de desenvolvimento, se ainda não estiver rodando
make run        # gera o build do frontend e o serve em http://127.0.0.1:8080
```

Trabalhando no frontend, use dois terminais e abra
<http://127.0.0.1:5173>. O Vite recarrega a cada mudança e encaminha `/api`
para o gateway:

```bash
make dev-gateway
make dev-web
```

## Configuração

O gateway lê os clusters de um arquivo TOML, passado com `--config` ou em
`CRATEDECK_CONFIG`. O `make run` usa o `gateway/cratedeck.dev.toml`, que
aponta para o cluster de desenvolvimento:

```toml
[[clusters]]
id = "dev"                      # letras minúsculas, dígitos, hifens
label = "Development cluster"   # o que a tela mostra
url = "http://127.0.0.1:4200"   # http(s), só host e porta
```

O gateway recusa um arquivo que não consegue usar, e diz por quê: uma chave
desconhecida, um id duplicado, ou uma URL que não seja só
`http(s)://host:porta`. Uma URL com credenciais também é recusada. A
autenticação num cluster chega com uma issue própria.

O gateway escuta em `127.0.0.1:8080`, só nesta máquina. Mude com `--host` e
`--port` no `python -m cratedeck_gateway`.

## Segurança

- Toda resposta leva uma Content-Security-Policy que só permite esta
  origem, e recusa ser exibida dentro de um frame.
- A API nunca devolve o endereço de um cluster. Se um cluster não puder ser
  alcançado, o motivo vai para o log do gateway, não para o navegador.
- As mensagens de erro do CrateDB são mostradas como texto, nunca como
  HTML.
- O gateway não segue um redirecionamento vindo de um cluster: um nó que
  responde com um é tratado como inacessível, então um cluster não
  consegue mandar o gateway para outro host.
- O gateway ainda não tem login próprio. Quem alcança a porta dele pode
  usá-lo, então mantenha o padrão `127.0.0.1`; se ele precisar ser
  alcançado de outro lugar, ponha-o atrás de um reverse proxy que
  autentique e sirva HTTPS (e envie `Strict-Transport-Security`).

As regras por trás disso estão no [SECURITY.pt-BR.md](../SECURITY.pt-BR.md),
"Design rules for the app".
