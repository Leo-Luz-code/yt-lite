# YT-Lite — Edição Ultra-Rápida & Zero-Rastro

Cliente **ultraleve, rápido e focado em privacidade** para YouTube (Windows e Linux), projetado para entregar navegação instantânea, reprodução acelerada por hardware no **mpv** e **zero vazamentos do navegador para o Google**.

---

## 1. Visão Geral & Arquitetura

```text
Navegador (127.0.0.1:8765)
   │  • Zero conexões diretas ao Google/YouTube (CSP estrita)
   │  • Thumbnails 100% via /api/thumb (ETag 304 + LRU em RAM)
   │  • Event Delegation + content-visibility: auto + cache local de abas
   ▼
Servidor Local Python 3.13 (app.py — HTTP/1.1 Keep-Alive + TCP_NODELAY + Gzip)
   ├─► InnerTube TLS Keep-Alive Pool (busca anônima gzip em ~800 ms)
   ├─► yt_dlp in-process RAM Pool (apenas os 20 extratores do YouTube, sem PyInstaller)
   ├─► Prefetch Latest-Intent-Wins (/api/prefetch no hover de 120 ms)
   ├─► Downloader assíncrono MP3/MP4 (yt_dlp + FFmpeg → Downloads/YT-Lite)
   └─► MpvController IPC em lote (Named Pipe no Windows / Unix Socket no Linux)
           ▼
      mpv (instância única, H.264/VP9 por hardware, 36 MiB demuxer, ytlite-mpv.lua)
```

### Compatibilidade

| Interface | Linux | Windows |
|---|---|---|
| **Web local (`app.py` + `index.html`)** | ✅ Suportado (`./run.sh`) | ✅ Suportado (`run.bat` ou `python -B -OO app.py`) |
| **Desktop nativo GTK3 (`desktop.py`)** | ✅ Suportado (`./run-desktop.sh`) | ❌ Não nativo (requer PyGObject/GTK3 via MSYS2) |

---

## 2. Instalação & Como Executar

### Windows (ambiente completo instalado e validado)
1. Instale `yt-dlp` (que já inclui **`Deno`** para desafios JS do YouTube e **`FFmpeg`**) e o **`mpv`** oficial portátil via `winget`:
   ```powershell
   winget install --id yt-dlp.yt-dlp --exact --source winget
   winget install --id mpv-player.mpv-CI.MSVC --exact --source winget
   ```
2. Instale `yt-dlp[default]` nativamente no Python para execução **em memória** (elimina o overhead de 3,2s de desempacotamento do `.exe` PyInstaller):
   ```powershell
   python -m pip install -U --no-cache-dir "yt-dlp[default]"
   ```
3. Execute **`run.bat`** (ou `python -B -OO app.py` em um terminal novo para carregar o `PATH`) e abra **`http://127.0.0.1:8765`**.

### Linux (Ubuntu / Debian)
```bash
sudo apt update && sudo apt install -y mpv yt-dlp ffmpeg
python3 -m pip install --user -U --no-cache-dir "yt-dlp[default]"

# Versão Web local:
./run.sh

# Versão Desktop nativa GTK3 (opcional):
./run-desktop.sh
chmod +x install-desktop.sh && ./install-desktop.sh
```

---

## 3. Funcionalidades Implementadas

### Abas & Navegação
- **Recomendações, Inscrições e Assistir depois:** leitura via sessão do navegador configurado (com correção de detecção do perfil Firefox no Windows `Profiles/<perfil>`) ou arquivo `cookies.txt` Netscape.
- **⭐ Salvos (100% local):** lista própria de vídeos/playlists favoritos sem precisar de conta Google (`favorites.json`, ou 100% em RAM quando o **Modo Efêmero** está ativo).
- **Busca & Links Diretos:** busca anônima rápida via InnerTube ou colagem direta de URLs (`youtube.com/watch`, `youtu.be`, `/shorts/`, playlists e Mixes `RD...`) com remoção automática de parâmetros de rastreio.
- **Configurações & Privacidade:** qualidade padrão (`360p`, `480p`, `720p`, `1080p`), fonte de cookies (`Firefox`, `Chrome`, `Edge`, `Brave`, `Chromium`, `Opera`, `Vivaldi`, `cookies.txt` ou `Sem login / Modo Anônimo`), campo de **Proxy** (`socks5h://` / `http://`) e **Modo Efêmero (100% RAM)**.

### Barra de Controle ao Vivo do Player (via IPC em tempo real)
- **Transporte:** `⏮` (anterior na fila), `-10s`, `⏯` (pausar/continuar), `+10s`, `⏭` (próxima na fila).
- **Volume real (`0%` a `150%`):** botão mudo (`🔊`/`🔇`), slider arrastável com suporte à **roda do mouse** e persistência da sua preferência entre vídeos.
- **Velocidade (`0.25x` até `3.00x`):** presets rápidos **`1x | 1.25x | 1.5x | 2x | 2.5x | 3x`** e ajuste fino **`-` / `+` (`±0.25x`)**, com preservação de tom via **`scaletempo2`** (sem voz distorcida).
- **📌 PiP (Mini-Player):** alterna o `mpv` entre janela maximizada e mini-janela flutuante (`426×240`) sempre no topo no canto inferior direito.
- **💬 Legendas (`CC: OFF → PT → EN`):** extrai URLs `.vtt` (manuais ou automáticas) já durante a resolução do vídeo — sem requisição extra — e anexa direto no `mpv` com estilo legível.
- **🎙️ Modo Voz (`dynaudnorm`):** normalizador dinâmico de áudio para aulas, entrevistas e podcasts com voz baixa.
- **🔁 Loop A–B:** 1º clique marca o ponto **A**, 2º clique marca o ponto **B** e repete o trecho continuamente, 3º clique desativa.
- **📷 Print limpo:** captura o frame puro do vídeo (sem OSD/interface) em `Imagens/YT-Lite`.
- **🌙 Sleep Timer (`15 / 30 / 60 min`):** contagem regressiva ao vivo na barra; encerra o `mpv` automaticamente no servidor mesmo se a aba do navegador for fechada.

### Ações em Cada Card
- **Linha 1 (Reprodução):** `Assistir` | `Só áudio` | `+ Fila` (enfileira na mesma janela do `mpv` sem interromper o vídeo atual).
- **Linha 2 (Ferramentas):** `⬇ MP3` | `⬇ MP4` (downloads assíncronos em `Downloads/YT-Lite` com badge de progresso ao vivo no topo) | `☆`/`⭐` (salvar/remover dos Salvos locais) | `📋` (copiar link limpo sem rastreadores).

---

## 4. Atalhos de Teclado

### Na Interface Web (`index.html`)
| Atalho | Ação |
|---|---|
| `/` | Focar barra de busca / colar link |
| `Shift + Delete` | **Limpar rastro** (encerra `mpv`, zera caches/downloads em RAM e limpa a tela) |
| Roda do mouse sobre o volume | Ajustar volume em passos de `±5%` (`0%–150%`) |

### Dentro da Janela do `mpv` (`ytlite-mpv.lua`)
| Atalho | Ação |
|---|---|
| `↑` / `↓`, roda do mouse, `+` / `-`, `0` / `9` | Ajustar volume (`0%–150%` em passos de `5%`) com barra visual no OSD |
| `M` | Mutar / desmutar |
| `[` / `]` | Diminuir / aumentar velocidade em passos limpos de `0.25x` (`0.25x` até `3.00x`) |
| `C` | Alternar presets de velocidade (`1x → 1.25x → 1.5x → 1.75x → 2x → 2.5x → 3x → 1x`) |
| `Backspace` | Resetar velocidade para `1.00x` |
| `T` | Alternar **Mini-Player (PiP)** sempre no topo |
| `N` | Ativar / desativar **Normalizador de Voz (`dynaudnorm`)** |
| `B` | Marcar ponto A / ponto B / desativar **Loop A–B** |
| `V` | Mostrar / ocultar legendas |
| `R`, `Enter` ou `Espaço` (no fim) | Repetir vídeo do início (com fallback automático se o buffer de rede expirou) |
| `L` / `Shift + L` | Loop do vídeo atual / Loop da playlist |
| `<` / `>` | Faixa anterior / próxima da playlist/fila |
| `Shift + P` | Exibir título, velocidade, volume e posição da playlist no OSD |
| `q` / `Shift + Q` | Fechar limpamente **sem gravar** histórico `watch_later` em disco |

---

## 5. Otimizações de Desempenho & Benchmarks Reais

Medições realizadas no ambiente Windows 11 (`AMD Ryzen 5 3500U` / `Radeon Vega 8`, Python 3.13.14, `mpv 0.42.0`, `yt-dlp 2026.12.12`):

| Operação / Métrica | Antes | Depois | Melhoria |
|---|---:|---:|---|
| `GET /api/status` | ~3.500 ms | **10,95 ms** | **~320x mais rápido** |
| Busca no YouTube (ao vivo) | 5.737 ms (`yt-dlp.exe`) | **~829 ms** (InnerTube TLS+gzip) | **~6,9x mais rápido** |
| Busca / aba em cache | ~5.737 ms | **1,19 ms** (servidor) / **< 1 ms** (cliente) | **~4.800x mais rápido** |
| `GET /` (HTML da interface) | Disco + gzip a cada hit | **1,21 ms** (pré-comprimido em RAM) | **0 leitura de disco** |
| Thumbnail repetida (`/api/thumb`) | Requisição ao Google | **1,17 ms (`ETag 304`, 0 bytes)** | **Zero tráfego externo** |
| Controle IPC do `mpv` (4 comandos) | 4 aberturas de pipe | **2,93 ms** (`_ipc_batch` em 1 pipe) | **~5x menor latência** |
| Extratores carregados no `yt_dlp` | ~1.800 sites (67,6 MB WS) | **20 extratores YouTube (60,7 MB WS)** | **-7 a 10 MB RAM + match 90x mais rápido** |
| Buffer demuxer do `mpv` | 96 MiB (`64+32`) | **36 MiB (`24+12`) + 4 threads** | **-60 MB RAM por sessão** |
| Decodificação de vídeo (Vega 8 / notebooks) | AV1 em CPU (100% software) | **Prioriza H.264/VP9 (`[vcodec!^=av01]`)** | **Hardware decode (`d3d11va`) ativo** |

### Outras otimizações arquiteturais aplicadas
- **Pool unificado do `YoutubeDL` (`("stream", proxy)`):** compartilha o cache em RAM do `base.js` e conexões TLS entre todas as qualidades (`360p`–`1080p`) e `Só áudio`, com TTL de stream dinâmico baseado no parâmetro `expire=` do YouTube (até 30 min).
- **Prefetch *Latest-Intent-Wins*:** 1 único worker em segundo plano com sobrescrita da intenção mais recente e pausa automática durante scroll, evitando fila de extrações inúteis ao mover o mouse pelos cards.
- **Singleflight + Stale-While-Revalidate (SWR) + `TCP_NODELAY`:** elimina requisições concorrentes duplicadas e atrasos Nagle/Delayed-ACK no Windows.
- **DOM ultraleve (`index.html`):** `Event Delegation` único no grid (zero closures por card), `content-visibility: auto; contain: layout style paint;`, dimensões explícitas `320×180` nas thumbnails (zero *layout shift*) e micro-cache de 30s para troca instantânea de abas.

---

## 6. Privacidade, Segurança & Zero-Rastro

- **Isolamento total do navegador:** cabeçalhos `Content-Security-Policy: default-src 'none'; ... img-src 'self' data:; connect-src 'self'`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` e `Permissions-Policy`.
- **Proxy local de thumbnails (`/api/thumb`) anti-SSRF:** aceita apenas IDs de vídeo válidos ou hosts oficiais (`i.ytimg.com`, `i9.ytimg.com`, `img.youtube.com`, `yt3.ggpht.com`, `yt3.googleusercontent.com`), rejeitando qualquer outro host com `403`.
- **Anti-CSRF e anti-DNS-rebinding:** token criptográfico único por execução (`X-YTLite-Token`) obrigatório em todos os `POST` (`403` sem token) e bloqueio de cabeçalhos `Host` fora de `127.0.0.1` / `localhost` / `[::1]`.
- **Zero artefatos em disco:**
  - Removido `%TEMP%\ytlite-mpv.log` (limpo no boot e no pânico).
  - `mpv` com `--no-config --save-position-on-quit=no --resume-playback=no --write-filename-in-watch-later-config=no` e `Shift+Q` remapeado para saída limpa.
  - `yt-dlp` com `--no-cache-dir --ignore-config --no-mark-watched` e silenciamento de queries no terminal.
  - Launchers (`run.bat`, `run.sh`, `run-desktop.sh`) com `PYTHONDONTWRITEBYTECODE=1` e `-B -OO` (zero `__pycache__/*.pyc`).
- **Sanitização de URLs:** remove automaticamente `si`, `pp`, `feature`, `ab_channel`, `utm_*`, `embeds_referring_euri`, `source_ve_path` e `rco`.
- **Proxy + Modo Efêmero + Pânico:** roteia InnerTube, thumbnails, `yt-dlp` e `mpv` via `socks5h://` ou `http://`; no Modo Efêmero não grava `config.json` nem `favorites.json` e desativa `ETag` (`Cache-Control: no-store`).

---

## 7. Referência Rápida da API Local (`127.0.0.1:8765`)

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/` | Interface web pré-comprimida em RAM com token CSRF injetado |
| `GET` | `/api/status` | Versões (`mpv`, `yt-dlp`), configuração ativa, status de PiP, Sleep Timer e contagem de Salvos |
| `GET` | `/api/feed?type=home\|subs\|watchlater` | Feeds autenticados via `yt_dlp` in-process (cache SWR + Singleflight) |
| `GET` | `/api/search?q=<termo ou URL>` | Busca via InnerTube (ou resolução sanitizada de link direto colado) |
| `GET` | `/api/thumb?id=<vid>\|u=<b64>` | Proxy local de thumbnail com LRU em RAM, anti-SSRF e `ETag 304` |
| `GET` | `/api/favorites` | Lista de itens salvos localmente (ou em RAM no modo efêmero) |
| `GET` | `/api/downloads` | Status e progresso em tempo real dos downloads MP3/MP4 |
| `POST` | `/api/play` | Reproduz (`replace`) ou enfileira (`append`) vídeo/áudio na instância única do `mpv` |
| `POST` | `/api/prefetch` | Pré-resolve stream em segundo plano (*Latest-Intent-Wins*) |
| `POST` | `/api/mpv/control` | Controle ao vivo via IPC (`volume`, `speed`, `sub_lang`, `audio_norm`, `sleep_minutes`, `cmd`: `pause`/`mute`/`seek_back`/`seek_fwd`/`prev`/`next`/`pip`/`ab_loop`/`screenshot`) |
| `POST` | `/api/mpv/stop` | Encerra o `mpv` e cancela Sleep Timer ativo |
| `POST` | `/api/favorites/toggle` | Adiciona ou remove item dos Salvos locais |
| `POST` | `/api/download` | Inicia download assíncrono `mp3` ou `mp4` para `Downloads/YT-Lite` |
| `POST` | `/api/config` | Salva configurações (com validação de proxy e limpeza seletiva de cache) |
| `POST` | `/api/cache/clear` | Limpa caches de feeds, buscas, streams e thumbnails em RAM |
| `POST` | `/api/panic` | Limpeza total em RAM, encerramento do `mpv` e remoção de rastros |

*(Todas as rotas `POST` exigem cabeçalho `X-YTLite-Token` válido.)*

---

## 8. Resumo das Correções de Bugs da Auditoria

- **Firefox no Windows (`app.py`):** removido prefixo `Profiles/` lido de `profiles.ini` ao passar `--cookies-from-browser firefox:<perfil>` para o `yt-dlp`.
- **Propriedade somente-leitura `eof-reached` (`ytlite-mpv.lua`):** corrigido replay no fim do vídeo com `seek 0 absolute` + fallback `playlist-play-index current`, e atalhos forçados (`add_forced_key_binding`) sobre o `input.conf` padrão do `mpv`.
- **Race condition de abas/buscas (`index.html`):** adicionado `AbortController` + contador sequencial para respostas lentas não sobrescreverem buscas novas.
- **HTTP/1.1 Keep-Alive em rejeições (`app.py`):** adicionado `Connection: close` em respostas `400`/`403`/`413` e drenagem consistente de corpo em `do_POST` evitando dessincronização de socket.
- **Thumbnails de playlists (`app.py` + `desktop.py`):** geração de URL `i.ytimg.com/vi/<id>` restrita a IDs de vídeo válidos de 11 caracteres e filtro de URLs relativas em `desktop.py`.
- **Opções faltantes na UI (`index.html` + `desktop.py`):** adicionados `1080p`, navegadores `Edge` e `Opera`, e banner de dependências sensível ao sistema operacional (`winget` no Windows / `apt` no Linux).
