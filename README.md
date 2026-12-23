# YT-Lite

Cliente **ultraleve** para YouTube criado para rodar confortavelmente em notebooks modestos (desenvolvido em um PC com **2 núcleos e 1,6 GiB de RAM** rodando Ubuntu/Lubuntu LXQt).

Ele puxa **Recomendações**, **Inscrições**, **Assistir depois** e **Busca** usando `yt-dlp` e abre os vídeos ou apenas o áudio diretamente no **mpv** — **zero dependências Python externas**.

## Por que criei este projeto?

Abrir o YouTube no navegador em um notebook com menos de 2 GB de RAM consome centenas de MB só para carregar a interface. O YT-Lite resolve isso separando a navegação da reprodução:

| Abordagem | RAM aproximada (só a interface) |
|---|---|
| Firefox + aba do YouTube | ~500 – 900 MB |
| **YT-Lite Desktop (GTK3 nativo)** | **~43 MB** |

## Versões disponíveis

- **Web local (`app.py` + `index.html`)** — Linux e Windows.
- **Desktop nativo GTK3 (`desktop.py`)** — Linux (sem abrir navegador).

## Compatibilidade

| Recurso | Linux | Windows |
|---|---|---|
| Versão Web local (`app.py`) | ✅ Suportado | ✅ Suportado (`run.bat` ou `python app.py`) |
| Versão Desktop GTK3 (`desktop.py`) | ✅ Suportado | ❌ Não nativo (exige PyGObject/GTK3 via MSYS2) |

## Pré-requisitos

Instale o **Python 3**, **mpv** e uma versão **atualizada** do **yt-dlp**:

- **Linux (Ubuntu/Debian):**
  ```bash
  sudo apt update && sudo apt install -y mpv yt-dlp
  ```
  *(Dica: o `yt-dlp` dos repositórios do Ubuntu costuma ficar desatualizado; se os feeds vierem vazios, baixe o binário oficial para `~/.local/bin/yt-dlp` — o app dá preferência a ele automaticamente.)*

- **Windows:**
  Instale `python`, `mpv` e `yt-dlp` (por exemplo via `winget`) garantindo que estejam no `PATH`.

## Como executar

### Versão Web local (Linux / Windows)
```bash
# Linux
./run.sh

# Windows
run.bat
# ou: python app.py
```
Depois abra `http://127.0.0.1:8765`.

### Versão Desktop nativa GTK3 (Linux)
```bash
./run-desktop.sh
```
Para adicionar o **YT-Lite** com ícone ao menu de aplicativos do Linux:
```bash
chmod +x install-desktop.sh && ./install-desktop.sh
```

## Recursos

- **Recomendações, Inscrições e Assistir depois** usando cookies da sua sessão (detecção automática do perfil ativo do Firefox no Linux e Windows, ou `cookies.txt` local).
- **Busca rápida** (`ytsearch`) com atalho `/` (ou `Ctrl+L` no GTK3).
- **Botão "Assistir"** (`mpv` com decodificação por hardware segura `--hwdec=auto-safe` e limite de resolução: `720p`, `480p` ou `360p`).
- **Botão "Só áudio"** (`mpv --no-video`, ideal para músicas e podcasts).
- **Suporte a playlists e Mixes do YouTube** (converte automaticamente `/playlist?list=RD<id>` para `/watch?v=<id>&list=RD<id>` e limita Mixes infinitos a 25 faixas para carregamento rápido).
- **Controles extras no player (`ytlite-mpv.lua`)**:
  - **`R` ou `Enter` (no fim)** — repetir o vídeo atual do início.
  - **`L`** — ativar/desativar loop do vídeo atual.
  - **`Shift+L`** — ativar/desativar loop da playlist.
  - **`<` / `>`** — faixa anterior / próxima na playlist.
  - **`Shift+P`** — exibir posição e título da faixa atual no OSD.
  - **`--keep-open=yes`** — o player não fecha sozinho ao acabar o vídeo; exibe opção de repetir ou ativar loop na tela.
- **Cache em memória (10 min)** para navegação instantânea sem reexecutar o `yt-dlp` a cada troca de aba.
- **Thumbnails JPEG leves (`mqdefault.jpg`)** em vez de WebP para compatibilidade e economia de RAM no GTK3.
- **Log de diagnóstico** do `mpv` salvo na pasta temporária do sistema (`ytlite-mpv.log`).

## Decisões técnicas interessantes

- **Cookies apenas nos feeds, não na reprodução:** no YouTube atual, ler a Home/Inscrições exige cookies, enquanto passar cookies diretamente para o `mpv`/`yt-dlp` reproduzir vídeos pode falhar sem PO token. Separar os dois fluxos deixou tudo estável.
- **Zero frameworks / zero `pip install`:** apenas biblioteca padrão do Python (`http.server`, `subprocess`, `configparser`, `tempfile`, `threading`) e HTML/CSS/JS puro (ou PyGObject/GTK3 na versão desktop).
- **Abertura imediata da janela do `mpv`:** `--force-window=immediate` evita a sensação de travamento enquanto o `yt-dlp` resolve o stream.
- **Prioridade para streams HLS (`m3u8`):** evita erros `HTTP 403 Forbidden` que ocorrem em streams DASH de videoclipes oficiais (gravadoras/VEVO) no `yt-dlp`, mantendo fallback automático para outros formatos.
- **Persistência de estado da janela:** a versão GTK3 salva e restaura automaticamente se estava maximizada ao fechar.
