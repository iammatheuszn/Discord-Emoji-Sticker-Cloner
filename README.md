# Discord Emoji & Sticker Cloner

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-2ea44f)](LICENSE)
[![Plataforma](https://img.shields.io/badge/plataforma-Windows-0078D6?logo=windows&logoColor=white)](#requisitos)

Ferramenta de linha de comando que baixa **todos os emojis e stickers** de um servidor do Discord e empacota tudo em um único `.zip`, com duas pastas: `emoji/` e `stickers/`.

Sem dependências externas — só a biblioteca padrão do Python.

---

## ⚠️ Aviso importante

Automatizar uma **conta de usuário** (selfbot) viola os [Termos de Serviço do Discord](https://discord.com/terms) e pode resultar no **banimento da conta**. Use por sua conta e risco.

- Nunca use o token de outra pessoa.
- Se o objetivo é só arquivar/transferir os emojis, rode com **token de BOT** (`--bot`) e um bot que esteja no servidor — é a rota sem esse risco.
- O token nunca é gravado em disco nem impresso na tela.

---

## Recursos

- **Modo assistente** (`start.bat`): pede o token, valida na hora, mostra o servidor encontrado e pergunta o nome do `.zip`.
- **Validação automática** do token em `GET /users/@me` — detecta sozinho se é token de conta ou de BOT.
- **Nome do `.zip` sugerido** a partir do nome do servidor; o arquivo sempre sai na pasta do script.
- **Emojis animados** baixados como `.gif`, estáticos como `.png`.
- **Stickers** nos três formatos: PNG, APNG e Lottie (`.json`).
- **Downloads em paralelo** (8 por padrão) com retry e respeito a rate limit (`429` / `Retry-After`).
- **Nomes de arquivo seguros**: caracteres inválidos do Windows sanitizados, nomes reservados (`CON`, `NUL`, ...) tratados, e duplicados renomeados com o ID.
- **`manifest.json` opcional** com ID, nome e formato de cada item.
- **Nada de dependência**: `pip install` não é necessário.

---

## Requisitos

- Windows (o `start.bat` é para Windows; o `cloner.py` roda em qualquer SO com Python).
- Python 3.10 ou superior instalado, com a opção **"Add python.exe to PATH"** marcada.

---

## Como usar

### Modo assistente (recomendado)

1. Baixe/clone o repositório.
2. Dê **duplo clique em `start.bat`**.
3. Cole o token (aparece como `*****`), aperte `Enter`.
4. Cole o ID do servidor (ou o link dele).
5. Confirme o nome do `.zip` (ou aperte `Enter` para o nome sugerido).

Sessão de exemplo:

```text
=================================================================
  CLONADOR DE EMOJIS E STICKERS
=================================================================
  O .zip e salvo nesta mesma pasta.
  AVISO: usar token de conta (selfbot) viola os ToS do Discord
         e pode banir a conta. Token de BOT sempre que der.
=================================================================

  Para colar: Ctrl+V ou botao direito do mouse.
  Enquanto digita, o token aparece como ***** (isso e normal).
  Se a janela parecer travada: aperte Esc uma vez e tente de novo.

Token: *********
  .. validando token
  ok! logado como conta: usuario (id 123456789012345678)

ID do servidor (ou o link dele): 987654321098765432
  .. buscando servidor
  ok! Meu Servidor: 42 emoji(s) e 7 sticker(s)

Nome do .zip [meu-servidor.zip]:
baixando 49 arquivo(s) com 8 conexao(oes)...
  [  1/49] + emoji/pepe.png (12.4 KB)
  [  2/49] + emoji/festa.gif (48.1 KB)
  [  3/49] + stickers/gato.png (64.0 KB)
  ...

pronto: 42 emoji(s) + 7 sticker(s) -> C:\caminho\meu-servidor.zip (3.21 MB)
```

### Linha de comando

```powershell
python cloner.py -g 123456789012345678 -z pacote.zip

# token por variável de ambiente (evita ficar no histórico do shell)
$env:DISCORD_TOKEN = "..."; python cloner.py -g 123456789012345678 -z pacote.zip

# usando token de BOT
$env:DISCORD_TOKEN = "..."; python cloner.py --bot -g 123456789012345678 -z pacote.zip

# só listar o que seria baixado
python cloner.py -g 123456789012345678 -z pacote.zip --dry-run
```

### Opções

| Flag | Descrição |
|---|---|
| `-g`, `--guild` | ID do servidor (aceita link). Sem ele, abre o modo assistente. |
| `-z`, `--zip` | Nome do `.zip` de saída. |
| `-t`, `--token` | Token. Prefira `DISCORD_TOKEN` (o `-t` fica no histórico do shell). |
| `--bot` | Trata o token como token de BOT. |
| `-i`, `--interactive` | Força o assistente interativo. |
| `-w`, `--workers` | Downloads simultâneos (padrão: 8). |
| `--timeout` | Timeout por requisição em segundos (padrão: 30). |
| `--manifest` | Inclui um `manifest.json` dentro do `.zip`. |
| `--dry-run` | Só lista os itens, sem baixar nada. |

---

## Estrutura do `.zip`

```text
meu-servidor.zip
├── emoji/
│   ├── pepe.png
│   └── festa.gif
├── stickers/
│   ├── gato.png
│   └── lottie.json
└── manifest.json      (apenas com --manifest)
```

---

## Como funciona

1. `GET /guilds/{id}` para pegar o nome do servidor e a lista de emojis/stickers.
2. Reforça a lista com `GET /guilds/{id}/emojis` e `GET /guilds/{id}/stickers`, mesclando e deduplicando por ID.
3. Baixa cada asset direto do CDN (`cdn.discordapp.com` / `media.discordapp.net`).
4. Grava tudo em um diretório temporário, monta o `.zip` e apaga o temporário.

Os arquivos baixados mantêm o nome original do emoji/sticker, sanitizado para o sistema de arquivos.

---

## Limitações

- A conta precisa ser **membro do servidor** para ver os emojis.
- Emojis de servidor que você não tem acesso não são clonados.
- O Discord pode mudar endpoints/formato dos assets a qualquer momento; issues são bem-vindas.

---

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](LICENSE).

---

> Este projeto não é afiliado ao Discord Inc. "Discord" é uma marca registrada de seus respectivos donos.
