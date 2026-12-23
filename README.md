# YT-Lite

Interface web **ultraleve** para navegar no YouTube (recomendações, inscrições, assistir depois e busca) e abrir vídeos ou áudio direto no **mpv** via **yt-dlp** — sem dependências Python extras.

## 1. Dependências do sistema

No Ubuntu, instale `mpv` e `yt-dlp`:

```bash
sudo apt update && sudo apt install -y mpv yt-dlp
```

> Dica: se no futuro o YouTube mudar algo e o `yt-dlp` começar a falhar, atualize-o (`sudo yt-dlp -U` ou via binário oficial do GitHub).

## 2. Como rodar

```bash
cd /media/leonardo/SD32GB/Projetos/yt-lite
chmod +x run.sh
./run.sh
```

Depois abra no navegador:

```text
http://127.0.0.1:8765
```

## 3. Recomendações e Inscrições da sua conta

A API oficial do YouTube não retorna o feed de recomendações da Home, então o YT-Lite usa os cookies da sua conta via `yt-dlp`:

- **Modo automático (padrão):** usa `cookies.txt` (se existir nesta pasta) ou lê direto do **Firefox**.
- Na aba **Config** da interface você pode escolher o navegador (`firefox`, `chromium`, `chrome`, `brave`, `vivaldi`), usar apenas `cookies.txt` ou desativar cookies (neste caso a busca continua funcionando).

## 4. Recursos

- **Assistir:** abre no `mpv` limitado à qualidade escolhida (`720p`, `480p` ou `360p`).
- **Só áudio:** abre no `mpv --no-video` (ideal para músicas/podcasts).
- **Cache em memória (10 min):** trocar de aba é instantâneo sem reexecutar o `yt-dlp` toda hora.
- **Atalho:** pressione `/` para focar a barra de busca.
