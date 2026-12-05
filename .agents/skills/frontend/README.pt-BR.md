# Frontend

[English](SKILL.md) · **Português**

> Tradução para leitura. O agente carrega a versão em inglês, que é a referência: se as duas divergirem, vale o inglês.

**Quando usar:** ao escrever ou alterar o frontend React do cratedeck (web/): uma tela ou componente, uma chamada ao gateway, a renderização de dados do CrateDB, os estados de carregando e de erro, as dependências do frontend, ou os testes do frontend. React 19, Vite, TypeScript, pnpm, Vitest.

Uma single-page app em `web/`: React 19, TypeScript, gerada pelo Vite na
pasta estática do gateway e servida por ele. Fala só com o `/api` do
gateway (skill `gateway`), nunca com o CrateDB.

## Estrutura

| Arquivo | Contém |
| --- | --- |
| `src/api.ts` | toda chamada ao gateway, uma função por endpoint, e o `ApiError` |
| `src/App.tsx` | a tela; componentes ao lado dela até valer a pena uma pasta por tela |
| `src/*.test.tsx` | os testes, ao lado do que testam |
| `src/index.css` | os estilos; só fontes do sistema |
| `vite.config.ts` | o build para `gateway/src/cratedeck_gateway/static`, o servidor de desenvolvimento e seu proxy de `/api`, o Vitest |
| `eslint.config.js` | o lint, incluindo as proibições abaixo |

## Falando com o gateway

- Só pelo `api.ts`. Um endpoint novo é uma função nova ali, com o tipo de
  retorno; um componente nunca chama `fetch` diretamente.
- Os caminhos são relativos (`/api/...`): mesma origem, que a CSP exige.
  Um id entra num caminho via `encodeURIComponent`.
- Toda falha vira um `ApiError` cuja `message` pode ser mostrada: a
  `message` do próprio gateway, ou uma frase que o `api.ts` escreve. Um
  componente mostra `error.message` e nada de uma exceção crua.
- A função de cada endpoint passa um type guard ao `get()`: uma resposta
  com formato errado é um `ApiError`, não um crash que apaga a página.

## Renderizando dados

Todo valor do CrateDB é renderizado como texto (`SECURITY.md`, regra 2):
só texto e atributos JSX.

- Proibidos, e o ESLint falha neles: `dangerouslySetInnerHTML`, atribuir
  `innerHTML` ou `outerHTML`, `insertAdjacentHTML`, `eval`, `new Function`,
  URLs `javascript:`. O `p/react` do
  semgrep confere o mesmo.
- Um valor do banco nunca vira `href`, `src`, `action` ou `style` sem uma
  lista do que é permitido: uma URL `javascript:` é texto que executa.
- A CSP só permite esta origem: nenhuma tag `<script>` ou `<style>`
  inline, nenhum atributo `style={...}` (o `style-src 'self'` o bloqueia:
  use uma classe), nenhuma fonte, imagem ou script de outro lugar. Uma
  biblioteca que precise disso não serve.

## Estado

- Um carregamento é um `Load<T>`: `{ state: "loading" }`, `{ state:
  "error", message }` ou `{ state: "ready", value }`. Toda tela mostra os
  três, mais o caso vazio em palavras: carregando é um `role="status"`, um
  erro é um `role="alert"` que nomeia o que falhou.
- O `useEffect` carrega, com uma flag `current` posta em `false` na
  limpeza, para que uma resposta atrasada nunca atualize um componente
  desmontado.
- Uma falha numa parte não apaga a tela: um cluster inacessível é uma
  linha com o seu erro, os outros continuam aparecendo (`ClusterRow`).
- Estado local até a necessidade aparecer. Uma biblioteca de estado, um
  router ou um kit de componentes é uma decisão de dependência, tomada
  numa issue.

## Acessibilidade

HTML semântico primeiro: tabelas com `<caption>` e `scope`, títulos em
ordem, rótulo em todo campo, `role="alert"` para um erro (dentro de uma
célula de tabela, nunca nela: a célula mantém o seu papel). O agente `ux`
revisa toda mudança numa tela.

## Dependências

pnpm, versões exatas no `package.json`, `web/pnpm-lock.yaml`. Uma release
com menos de sete dias não é instalada (`minimumReleaseAge` no
`pnpm-workspace.yaml`). Uma correção de segurança mais nova que isso ganha
uma entrada exata `pacote@versão` no `minimumReleaseAgeExclude`, e um
override quando uma dependência ainda pede a versão vulnerável; os dois
dizem quando podem sair. Uma dependência nova precisa de uma nota de
segurança e de uma revisão do `cybersec`.

## Testes

- Vitest e Testing Library, em jsdom. A fronteira de rede é o `fetch`:
  substitua-o com `vi.stubGlobal("fetch", ...)` respondendo por caminho,
  como o `gateway()` do `App.test.tsx` faz. Nenhum teste chega ao gateway.
- Busque por papel e texto visível, como uma pessoa encontra as coisas,
  não por classe ou test id.
- Cada estado tem um teste: carregando vira pronto (segure a resposta com
  uma promise que o teste resolve); vazio; o erro do gateway; o gateway
  sem responder; uma resposta que não é JSON; uma resposta com formato
  errado.
- Uma tela que mostra dados do CrateDB tem um teste de que um valor hostil
  (`<img src=x onerror=...>`) aparece como texto e não cria elemento.

## Comandos

```bash
make dev-gateway & make dev-web          # http://127.0.0.1:5173, recarrega ao salvar
make lint types test                     # as verificações do frontend, com as do gateway
npm exec --yes --package=pnpm@<PNPM_VERSION> -- pnpm --dir web add -E <pacote>@<versão>
```
