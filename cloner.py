from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib import error, parse, request

API_BASE = "https://discord.com/api/v10"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)
EMOJI_FOLDER = "emoji"
STICKER_FOLDER = "stickers"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}

def log(msg: str = "") -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"), flush=True)

class ApiError(Exception):
    pass

class AuthError(ApiError):
    pass

class Forbidden(ApiError):
    pass

class NotFound(ApiError):
    pass

def http_get(url: str, headers: dict | None = None, timeout: int = 30):
    req = request.Request(url, headers=headers or {}, method="GET")
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return resp.getcode(), resp.headers, resp.read()
    except error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:
            body = b""
        return exc.code, exc.headers, body
    except (error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ApiError(f"falha de rede: {reason}") from exc

def api_get(token: str, path: str, params: dict | None = None,
            timeout: int = 30, retries: int = 5):
    url = API_BASE + path
    if params:
        url += "?" + parse.urlencode(params)
    headers = {
        "Authorization": token,
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }
    for attempt in range(1, retries + 1):
        status, resp_headers, body = http_get(url, headers, timeout)
        if status == 200:
            return json.loads(body.decode("utf-8"))
        if status == 429:
            wait = 1.0
            try:
                wait = float(json.loads(body).get("retry_after", 1.0))
            except Exception:
                try:
                    wait = float(resp_headers.get("Retry-After", 1.0))
                except Exception:
                    pass
            if attempt == retries:
                break
            log(f"  .. rate limit, aguardando {wait:.1f}s")
            time.sleep(max(wait, 0.5))
            continue
        if 500 <= status < 600:
            if attempt == retries:
                break
            time.sleep(1.5 * attempt)
            continue
        if status == 401:
            raise AuthError("token invalido ou expirado (HTTP 401)")
        if status == 403:
            raise Forbidden("sem permissao para ver este servidor (HTTP 403)")
        if status == 404:
            raise NotFound("servidor nao encontrado ou voce nao e membro (HTTP 404)")
        detail = body.decode("utf-8", "replace")[:200]
        raise ApiError(f"HTTP {status}: {detail}")
    raise ApiError(f"limite de tentativas excedido em {path}")

def collect(token: str, guild_id: str, timeout: int):
    guild = api_get(token, f"/guilds/{guild_id}", {"with_counts": "false"}, timeout)
    name = guild.get("name") or guild_id
    emojis = list(guild.get("emojis") or [])
    stickers = list(guild.get("stickers") or [])

    try:
        extra = api_get(token, f"/guilds/{guild_id}/emojis", timeout=timeout)
        if isinstance(extra, list) and extra:
            emojis = extra
    except (Forbidden, NotFound):
        pass

    try:
        extra = api_get(token, f"/guilds/{guild_id}/stickers", timeout=timeout)
        if isinstance(extra, list) and extra:
            stickers = extra
    except (Forbidden, NotFound):
        pass

    return name, dedupe(emojis), dedupe(stickers)

def dedupe(items):
    seen = set()
    out = []
    for item in items:
        item_id = str(item.get("id") or "")
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        out.append(item)
    return out

def emoji_urls(emoji):
    eid = emoji["id"]
    if emoji.get("animated"):
        return [f"https://cdn.discordapp.com/emojis/{eid}.gif"]
    return [
        f"https://cdn.discordapp.com/emojis/{eid}.png",
        f"https://cdn.discordapp.com/emojis/{eid}.webp",
        f"https://media.discordapp.net/emojis/{eid}.png",
    ]

def sticker_urls(sticker):
    sid = sticker["id"]
    fmt = int(sticker.get("format_type") or 1)
    if fmt == 3:
        return [
            f"https://discord.com/stickers/{sid}.json",
            f"https://cdn.discordapp.com/stickers/{sid}.json",
            f"https://media.discordapp.net/stickers/{sid}.json",
        ]
    return [
        f"https://media.discordapp.net/stickers/{sid}.png",
        f"https://cdn.discordapp.com/stickers/{sid}.png",
    ]

def safe_name(raw, fallback: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(raw or ""))
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = name[:64].strip(" .")
    if not name or name.lower() in RESERVED_NAMES:
        return fallback
    return name

def unique_stem(base: str, item_id: str, used: set) -> str:
    stem = base
    if stem.lower() in used:
        stem = f"{base}_{item_id}"
    counter = 2
    while stem.lower() in used:
        stem = f"{base}_{item_id}_{counter}"
        counter += 1
    used.add(stem.lower())
    return stem

def fetch_asset(urls, dest_dir: str, stem: str, timeout: int) -> str:
    last_error = None
    for url in urls:
        ext = os.path.splitext(parse.urlparse(url).path)[1].lower() or ".bin"
        try:
            status, _headers, body = http_get(url, {"User-Agent": USER_AGENT}, timeout)
        except ApiError as exc:
            last_error = exc
            continue
        if status == 200 and body:
            path = os.path.join(dest_dir, stem + ext)
            with open(path, "wb") as fh:
                fh.write(body)
            return path
        last_error = ApiError(f"HTTP {status}")
    raise last_error or ApiError("nenhuma URL respondeu")

def build_tasks(emojis, stickers, root: str):
    tasks = []
    used = set()
    for emoji in emojis:
        item_id = str(emoji["id"])
        base = safe_name(emoji.get("name"), f"emoji_{item_id}")
        tasks.append({
            "kind": "emoji",
            "id": item_id,
            "name": emoji.get("name") or item_id,
            "folder": EMOJI_FOLDER,
            "stem": unique_stem(base, item_id, used),
            "urls": emoji_urls(emoji),
            "animated": bool(emoji.get("animated")),
        })
    used = set()
    for sticker in stickers:
        item_id = str(sticker["id"])
        base = safe_name(sticker.get("name"), f"sticker_{item_id}")
        tasks.append({
            "kind": "sticker",
            "id": item_id,
            "name": sticker.get("name") or item_id,
            "folder": STICKER_FOLDER,
            "stem": unique_stem(base, item_id, used),
            "urls": sticker_urls(sticker),
            "format_type": int(sticker.get("format_type") or 1),
        })
    return tasks

def run_downloads(tasks, root: str, workers: int, timeout: int):
    ok, failed = [], []
    folders = {EMOJI_FOLDER: os.path.join(root, EMOJI_FOLDER),
               STICKER_FOLDER: os.path.join(root, STICKER_FOLDER)}
    for path in folders.values():
        os.makedirs(path, exist_ok=True)

    total = len(tasks)
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(fetch_asset, t["urls"], folders[t["folder"]],
                        t["stem"], timeout): t
            for t in tasks
        }
        for future in as_completed(futures):
            task = futures[future]
            done += 1
            try:
                task["path"] = future.result()
                ok.append(task)
                size = os.path.getsize(task["path"]) / 1024
                log(f"  [{done:>3}/{total}] + {task['folder']}/"
                    f"{os.path.basename(task['path'])}  ({size:.1f} KB)")
            except Exception as exc:
                failed.append((task, str(exc)))
                log(f"  [{done:>3}/{total}] ! {task['folder']}/{task['name']} -> {exc}")
    return ok, failed

def write_zip(zip_path: str, items, with_manifest: bool, meta: dict):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in items:
            arcname = f"{item['folder']}/{os.path.basename(item['path'])}"
            item["arcname"] = arcname
            zf.write(item["path"], arcname)
        if with_manifest:
            manifest = {
                "guild": meta.get("guild_id"),
                "guild_name": meta.get("guild_name"),
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "counts": {
                    "emoji": sum(1 for i in items if i["kind"] == "emoji"),
                    "stickers": sum(1 for i in items if i["kind"] == "sticker"),
                },
                "items": [
                    {k: item.get(k) for k in
                     ("kind", "id", "name", "folder", "arcname",
                      "animated", "format_type") if item.get(k) is not None}
                    for item in items
                ],
            }
            zf.writestr("manifest.json",
                        json.dumps(manifest, ensure_ascii=False, indent=2))

def parse_id(raw: str) -> str | None:
    match = re.search(r"\d{15,25}", str(raw or ""))
    return match.group(0) if match else None

def read_token(args) -> str:
    token = (args.token or os.environ.get("DISCORD_TOKEN") or "").strip().strip('"').strip("'")
    if not token:
        token = getpass.getpass("Token da conta: ").strip()
    return token

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cloner.py",
        description="Baixa emojis e stickers de um servidor e salva tudo num .zip.",
        epilog=(
            "exemplos:\n"
            "  python cloner.py -g 123456789012345678 -z pacote.zip\n"
            "  DISCORD_TOKEN=... python cloner.py -g 123 -z pacote -v\n\n"
            "AVISO: usar token de conta (selfbot) viola os ToS do Discord e pode\n"
            "banir a conta. Use a flag --bot com um token de bot sempre que puder."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-g", "--guild", default=None,
                        help="ID do servidor (sem ele, abre o modo interativo)")
    parser.add_argument("-z", "--zip", default=None,
                        help="nome do .zip de saida (sem ele, pergunta no assistente)")
    parser.add_argument("-t", "--token", default=None,
                        help="token (prefira a variavel DISCORD_TOKEN)")
    parser.add_argument("--bot", action="store_true",
                        help="trata o token como token de BOT (recomendado)")
    parser.add_argument("-w", "--workers", type=int, default=8,
                        help="downloads simultaneos (padrao: 8)")
    parser.add_argument("--timeout", type=int, default=30,
                        help="timeout em segundos por requisicao (padrao: 30)")
    parser.add_argument("--manifest", action="store_true",
                        help="inclui manifest.json com id/nome de cada item")
    parser.add_argument("-i", "--interactive", action="store_true",
                        help="assistente: pede token, valida, pede servidor e nome do zip")
    parser.add_argument("--dry-run", action="store_true",
                        help="so lista o que seria baixado, sem baixar")
    return parser

def slugify(text: str) -> str:
    value = re.sub(r"[^0-9A-Za-z]+", "-", str(text or "")).strip("-").lower()
    return value[:48] or "emojis"

def ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError as exc:
        raise KeyboardInterrupt from exc

def ask_secret(prompt: str) -> str:
    if os.name != "nt":
        try:
            return getpass.getpass(prompt)
        except (EOFError, KeyboardInterrupt):
            raise KeyboardInterrupt from None
        except Exception:
            return ask(prompt)

    try:
        import msvcrt
    except Exception:
        return ask(prompt)

    sys.stdout.write(prompt)
    sys.stdout.flush()
    buffer = []
    try:
        while True:
            char = msvcrt.getwch()
            if char in ("\r", "\n"):
                sys.stdout.write("\n")
                sys.stdout.flush()
                return "".join(buffer)
            if char in ("\x03", "\x1a"):
                sys.stdout.write("\n")
                raise KeyboardInterrupt
            if char == "\b":
                if buffer:
                    buffer.pop()
                    sys.stdout.write("\b \b")
                    sys.stdout.flush()
                continue
            if char in ("\x00", "\xe0"):
                msvcrt.getwch()
                continue
            if char == "\x16":
                continue
            if char.isprintable():
                buffer.append(char)
                sys.stdout.write("*")
                sys.stdout.flush()
    except (OSError, EOFError):
        return ask(prompt)

def resolve_auth(raw, timeout: int = 15):
    token = str(raw or "").strip().strip('"').strip("'").strip()
    if not token:
        raise AuthError("token vazio")
    if token.lower().startswith("bot "):
        attempts = [("bot", token[4:].strip())]
    else:
        attempts = [("user", token), ("bot", token)]
    last_error = None
    for kind, value in attempts:
        auth = ("Bot " if kind == "bot" else "") + value
        try:
            return auth, api_get(auth, "/users/@me", timeout=timeout), kind
        except AuthError as exc:
            last_error = exc
    raise last_error or AuthError("token invalido")

def prompt_token(timeout: int):
    attempts = 0
    while True:
        attempts += 1
        if attempts > 5:
            log("  ! muitas tentativas invalidas.")
            return None
        token = ask_secret("Token: ").strip()
        if not token:
            log("  ! nada digitado, tente de novo.")
            continue
        log("  .. validando token")
        try:
            auth, me, kind = resolve_auth(token, timeout)
        except AuthError:
            log("  ! token invalido ou expirado. confira e cole de novo.")
            continue
        except ApiError as exc:
            log(f"  ! erro de conexao: {exc}")
            continue
        label = "BOT" if kind == "bot" else "conta"
        log(f"  ok! logado como {label}: {me.get('username')} (id {me.get('id')})")
        return auth

def prompt_guild(auth: str, timeout: int):
    while True:
        raw = ask("ID do servidor (ou o link dele): ").strip()
        guild_id = parse_id(raw)
        if not guild_id:
            log("  ! nao achei um ID nisso. cole o ID (17-20 digitos) ou o link.")
            continue
        log("  .. buscando servidor")
        try:
            name, emojis, stickers = collect(auth, guild_id, timeout)
        except NotFound:
            log("  ! servidor nao encontrado, ou a conta nao e membro dele.")
            continue
        except Forbidden:
            log("  ! a conta nao tem permissao para ver esse servidor.")
            continue
        except ApiError as exc:
            log(f"  ! {exc}")
            continue
        log(f"  ok! {name}: {len(emojis)} emoji(s) e {len(stickers)} sticker(s)")
        return guild_id, name, emojis, stickers

def prompt_zip(guild_name: str) -> str:
    default = slugify(guild_name) + ".zip"
    raw = ask(f"Nome do .zip [{default}]: ").strip().strip('"').strip("'")
    raw = raw or default
    raw = re.split(r"[\\/]", raw)[-1].strip()
    if not raw:
        raw = default
    if not raw.lower().endswith(".zip"):
        raw += ".zip"
    return os.path.join(SCRIPT_DIR, raw)

def run_clone(auth, guild_id, guild_name, emojis, stickers, zip_path,
              workers, timeout, with_manifest, dry_run=False) -> int:
    if dry_run:
        for item in emojis:
            log(f"  [emoji]   {item.get('name')} ({item.get('id')})")
        for item in stickers:
            log(f"  [sticker] {item.get('name')} ({item.get('id')})")
        return 0

    if not emojis and not stickers:
        log("nada para baixar.")
        return 0

    meta = {"guild_id": guild_id, "guild_name": guild_name}

    with tempfile.TemporaryDirectory(prefix="clonar_emojis_") as tmp:
        tasks = build_tasks(emojis, stickers, tmp)
        log(f"baixando {len(tasks)} arquivo(s) com {workers} conexao(oes)...")
        ok, failed = run_downloads(tasks, tmp, workers, timeout)

        if not ok:
            log("nenhum arquivo baixado; zip nao gerado.")
            return 1

        write_zip(zip_path, ok, with_manifest, meta)

    size = os.path.getsize(zip_path) / (1024 * 1024)
    n_emoji = sum(1 for i in ok if i["kind"] == "emoji")
    n_sticker = sum(1 for i in ok if i["kind"] == "sticker")
    log("")
    log(f"pronto: {n_emoji} emoji(s) + {n_sticker} sticker(s) -> {zip_path} ({size:.2f} MB)")
    if failed:
        log(f"atencao: {len(failed)} item(ns) falharam e ficaram fora do zip.")
        for task, reason in failed[:10]:
            log(f"  - {task['folder']}/{task['name']}: {reason}")
    return 0 if not failed else 3

def cmd_interactive(args) -> int:
    log("=" * 64)
    log("  CLONADOR DE EMOJIS E STICKERS")
    log("=" * 64)
    log("  O .zip e salvo nesta mesma pasta.")
    log("  AVISO: usar token de conta (selfbot) viola os ToS do Discord")
    log("         e pode banir a conta. Token de BOT sempre que der.")
    log("=" * 64)
    log("")
    log("  Para colar: Ctrl+V ou botao direito do mouse.")
    log("  Enquanto digita, o token aparece como ***** (isso e normal).")
    log("  Se a janela parecer travada: aperte Esc uma vez e tente de novo.")
    log("")

    auth = prompt_token(args.timeout)
    if not auth:
        return 1
    log("")

    guild_id, guild_name, emojis, stickers = prompt_guild(auth, args.timeout)
    log("")

    zip_path = prompt_zip(guild_name)
    if os.path.exists(zip_path):
        answer = ask(f"  ! {os.path.basename(zip_path)} ja existe. sobrescrever? [s/N] ")
        if answer.strip().lower() not in ("s", "sim", "y", "yes"):
            log("cancelado.")
            return 0
    log("")

    return run_clone(auth, guild_id, guild_name, emojis, stickers, zip_path,
                     args.workers, args.timeout, args.manifest, args.dry_run)

def cmd_batch(args) -> int:
    guild_id = parse_id(args.guild)
    if not guild_id:
        log("erro: --guild precisa conter o ID numerico do servidor.")
        return 2

    token = read_token(args)
    if not token:
        log("erro: nenhum token informado.")
        return 2
    if args.bot and not token.lower().startswith("bot "):
        token = "Bot " + token

    try:
        auth, _me, _kind = resolve_auth(token, args.timeout)
    except AuthError as exc:
        log(f"erro: {exc}")
        log("       o token esta correto? ele pode ter expirado.")
        return 1
    except ApiError as exc:
        log(f"erro: {exc}")
        return 1

    zip_path = args.zip if args.zip.lower().endswith(".zip") else args.zip + ".zip"

    try:
        guild_name, emojis, stickers = collect(auth, guild_id, args.timeout)
    except AuthError as exc:
        log(f"erro: {exc}")
        return 1
    except Forbidden as exc:
        log(f"erro: {exc}")
        log("       voce precisa ser membro do servidor.")
        return 1
    except NotFound as exc:
        log(f"erro: {exc}")
        return 1
    except ApiError as exc:
        log(f"erro: {exc}")
        return 1

    log(f"servidor: {guild_name} ({guild_id})")
    log(f"encontrados: {len(emojis)} emoji(s), {len(stickers)} sticker(s)")

    return run_clone(auth, guild_id, guild_name, emojis, stickers, zip_path,
                     args.workers, args.timeout, args.manifest, args.dry_run)

def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.interactive or not (args.guild and args.zip):
            return cmd_interactive(args)
        return cmd_batch(args)
    except (KeyboardInterrupt, EOFError):
        log("\ncancelado.")
        return 130

if __name__ == "__main__":
    sys.exit(main())
