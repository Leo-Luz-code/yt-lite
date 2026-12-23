-- ytlite-mpv.lua: controles de loop, replay e playlist para o YT-Lite no mpv.

local mp = require("mp")

local function is_file_loop_on()
    local v = mp.get_property("loop-file")
    return v == "inf" or v == "force"
end

local function is_playlist_loop_on()
    local v = mp.get_property("loop-playlist")
    return v == "inf" or v == "force"
end

local function show_end_prompt()
    local loop_txt = is_file_loop_on() and "ON" or "OFF"
    local msg = "Fim do vídeo\n[R] ou [Enter] Repetir   |   [L] Loop: " .. loop_txt .. "   |   [Q] Fechar"
    mp.osd_message(msg, 3600)
end

local function replay_current()
    mp.set_property("eof-reached", "no")
    mp.commandv("seek", "0", "absolute", "exact")
    mp.set_property_bool("pause", false)
    mp.osd_message("Repetindo do início…", 2)
end

local function toggle_file_loop()
    if is_file_loop_on() then
        mp.set_property("loop-file", "no")
        mp.osd_message("Loop do vídeo: DESATIVADO", 2.5)
    else
        mp.set_property("loop-file", "inf")
        if mp.get_property_bool("eof-reached") then
            mp.commandv("seek", "0", "absolute", "exact")
            mp.set_property_bool("pause", false)
            mp.osd_message("Loop do vídeo: ATIVADO (reiniciando…)", 2.5)
        else
            mp.osd_message("Loop do vídeo: ATIVADO", 2.5)
        end
    end
end

local function toggle_playlist_loop()
    if is_playlist_loop_on() then
        mp.set_property("loop-playlist", "no")
        mp.osd_message("Loop da playlist: DESATIVADO", 2.5)
    else
        mp.set_property("loop-playlist", "inf")
        mp.osd_message("Loop da playlist: ATIVADO", 2.5)
    end
end

local function show_playlist_info()
    local count = mp.get_property_number("playlist-count", 0)
    local pos = mp.get_property_number("playlist-pos-1", 0)
    local title = mp.get_property("media-title", "")
    local loop_txt = is_file_loop_on() and "ON" or "OFF"
    if count > 1 then
        mp.osd_message(
            string.format("Playlist [%d/%d] • Loop: %s\n%s\n[<] Anterior   [>] Próximo", pos, count, loop_txt, title),
            4
        )
    else
        mp.osd_message(
            string.format("Loop: %s • [R] Repetir   [L] Loop\n%s", loop_txt, title),
            3
        )
    end
end

local function on_enter_key()
    if mp.get_property_bool("eof-reached") then
        replay_current()
    end
end

local function on_space_key()
    if mp.get_property_bool("eof-reached") then
        replay_current()
    else
        mp.commandv("cycle", "pause")
    end
end

-- Exibe aviso de repetir/loop quando chega ao fim com --keep-open=yes
mp.observe_property("eof-reached", "bool", function(_, reached)
    if reached and not is_file_loop_on() then
        show_end_prompt()
    end
end)

-- Ao trocar de faixa na playlist, mostra posição brevemente
mp.observe_property("playlist-pos-1", "number", function(_, pos)
    local count = mp.get_property_number("playlist-count", 0)
    if pos and count and count > 1 then
        mp.add_timeout(0.4, function()
            local title = mp.get_property("media-title", "")
            mp.osd_message(string.format("Playlist [%d/%d]: %s", pos, count, title), 3)
        end)
    end
end)

mp.add_key_binding("r", "ytlite-replay", replay_current)
mp.add_key_binding("l", "ytlite-loop-file", toggle_file_loop)
mp.add_key_binding("L", "ytlite-loop-playlist", toggle_playlist_loop)
mp.add_key_binding("P", "ytlite-playlist-info", show_playlist_info)
mp.add_key_binding("ENTER", "ytlite-enter-replay", on_enter_key)
mp.add_key_binding("SPACE", "ytlite-space-replay", on_space_key)
