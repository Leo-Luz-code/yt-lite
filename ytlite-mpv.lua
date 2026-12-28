-- ytlite-mpv.lua: controles de volume visual, velocidade (até 3x), PiP, normalizador de voz, loop A-B, legendas e playlist para o YT-Lite no mpv.

local mp = require("mp")

local SPEED_PRESETS = {1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0}
local NORM_AF = "@norm:lavfi=[dynaudnorm=f=150:g=15]"
local pip_on = false

local function is_file_loop_on()
    local v = mp.get_property("loop-file")
    return v == "inf" or v == "force"
end

local function is_playlist_loop_on()
    local v = mp.get_property("loop-playlist")
    return v == "inf" or v == "force"
end

local function build_volume_bar(vol)
    local slots = 20
    local filled = math.min(slots, math.max(0, math.floor((vol / 100) * slots + 0.5)))
    local bar = string.rep("█", filled) .. string.rep("░", slots - filled)
    if vol > 100 then
        local boost = math.min(10, math.floor(((vol - 100) / 50) * 10 + 0.5))
        bar = bar .. " +" .. string.rep("█", boost)
    end
    return bar
end

local function change_volume(delta)
    local vol = mp.get_property_number("volume", 100)
    local max_vol = mp.get_property_number("volume-max", 150)
    local new_vol = math.max(0, math.min(max_vol, math.floor((vol + delta) + 0.5)))
    if delta > 0 and mp.get_property_bool("mute", false) then
        mp.set_property_bool("mute", false)
    end
    mp.set_property_number("volume", new_vol)
    mp.osd_message(string.format("Volume: %d%%  [%s]", new_vol, build_volume_bar(new_vol)), 1.6)
end

local function toggle_mute()
    local muted = not mp.get_property_bool("mute", false)
    mp.set_property_bool("mute", muted)
    if muted then
        mp.osd_message("Volume: MUDO", 1.6)
    else
        local vol = math.floor(mp.get_property_number("volume", 100) + 0.5)
        mp.osd_message(string.format("Volume: %d%%  [%s]", vol, build_volume_bar(vol)), 1.6)
    end
end

local function set_speed(val)
    local clamped = math.max(0.25, math.min(3.0, math.floor(val * 100 + 0.5) / 100))
    mp.set_property_number("speed", clamped)
    mp.osd_message(string.format("Velocidade: %.2fx", clamped), 1.8)
end

local function step_speed(delta)
    local cur = mp.get_property_number("speed", 1.0)
    local snapped = math.floor((cur + delta) * 4 + 0.5) / 4
    set_speed(snapped)
end

local function cycle_speed_preset()
    local cur = mp.get_property_number("speed", 1.0)
    for _, preset in ipairs(SPEED_PRESETS) do
        if preset > cur + 0.01 then
            set_speed(preset)
            return
        end
    end
    set_speed(SPEED_PRESETS[1])
end

local function toggle_pip()
    pip_on = not pip_on
    if pip_on then
        mp.set_property_bool("fullscreen", false)
        mp.set_property_bool("window-maximized", false)
        mp.set_property_bool("ontop", true)
        mp.set_property("geometry", "426x240-24-48")
        mp.osd_message("📌 Mini-Player (PiP): ATIVADO", 1.8)
    else
        mp.set_property_bool("ontop", false)
        mp.set_property_bool("window-maximized", true)
        mp.osd_message("🗖 Janela Normal", 1.8)
    end
end

local function toggle_voice_norm()
    mp.commandv("af", "toggle", NORM_AF)
    local af_str = mp.get_property("af", "") or ""
    if string.find(af_str, "norm", 1, true) then
        mp.osd_message("🎙️ Normalizador de Voz: ATIVADO", 1.8)
    else
        mp.osd_message("🎙️ Normalizador de Voz: DESATIVADO", 1.8)
    end
end

local function toggle_ab_loop()
    mp.commandv("ab-loop")
    local a = mp.get_property("ab-loop-a", "no")
    local b = mp.get_property("ab-loop-b", "no")
    if a ~= "no" and b == "no" then
        mp.osd_message("🔁 Loop A–B: Ponto A marcado", 1.8)
    elseif a ~= "no" and b ~= "no" then
        mp.osd_message("🔁 Loop A–B: ATIVO", 1.8)
    else
        mp.osd_message("🔁 Loop A–B: DESATIVADO", 1.8)
    end
end

local function toggle_sub_visibility()
    local vis = not mp.get_property_bool("sub-visibility", true)
    mp.set_property_bool("sub-visibility", vis)
    mp.osd_message(vis and "💬 Legendas: VISÍVEIS" or "💬 Legendas: OCULTAS", 1.6)
end

local function show_end_prompt()
    local loop_txt = is_file_loop_on() and "ON" or "OFF"
    local spd = mp.get_property_number("speed", 1.0)
    local msg = string.format(
        "Fim do vídeo (%.2fx)\n[R]/[Enter] Repetir  |  [L] Loop: %s  |  [Q] Fechar\n[↑/↓ ou Scroll] Volume  |  [[ / ] ou C] Velocidade  |  [T] PiP",
        spd,
        loop_txt
    )
    mp.osd_message(msg, 3600)
end

local function replay_current()
    mp.commandv("seek", "0", "absolute")
    mp.set_property_bool("pause", false)
    mp.add_timeout(0.15, function()
        if mp.get_property_bool("eof-reached") then
            mp.commandv("playlist-play-index", "current")
            mp.set_property_bool("pause", false)
        end
    end)
    mp.osd_message("Repetindo do início…", 2)
end

local function toggle_file_loop()
    if is_file_loop_on() then
        mp.set_property("loop-file", "no")
        mp.osd_message("Loop do vídeo: DESATIVADO", 2.5)
    else
        mp.set_property("loop-file", "inf")
        if mp.get_property_bool("eof-reached") then
            mp.commandv("seek", "0", "absolute")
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
    local spd = mp.get_property_number("speed", 1.0)
    local vol = math.floor(mp.get_property_number("volume", 100) + 0.5)
    local loop_txt = is_file_loop_on() and "ON" or "OFF"
    if count > 1 then
        mp.osd_message(
            string.format(
                "Playlist [%d/%d] • %.2fx • Vol %d%% • Loop: %s\n%s\n[T] PiP  [N] Voz  [B] Loop A-B  [V] Legenda  |  [< / >] Faixas",
                pos, count, spd, vol, loop_txt, title
            ),
            4
        )
    else
        mp.osd_message(
            string.format(
                "%.2fx • Vol %d%% • Loop: %s • [R] Repetir  [L] Loop\n%s\n[T] PiP  [N] Voz  [B] Loop A-B  [V] Legenda  |  [↑/↓/Scroll] Vol",
                spd, vol, loop_txt, title
            ),
            3.5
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

-- Volume (forçado sobre input.conf padrão para setas e roda do mouse funcionarem intuitivamente)
mp.add_forced_key_binding("UP", "ytlite-vol-up-arrow", function() change_volume(5) end, {repeatable = true})
mp.add_forced_key_binding("DOWN", "ytlite-vol-down-arrow", function() change_volume(-5) end, {repeatable = true})
mp.add_forced_key_binding("WHEEL_UP", "ytlite-vol-wheel-up", function() change_volume(5) end, {repeatable = true})
mp.add_forced_key_binding("WHEEL_DOWN", "ytlite-vol-wheel-down", function() change_volume(-5) end, {repeatable = true})
mp.add_forced_key_binding("+", "ytlite-vol-plus", function() change_volume(5) end, {repeatable = true})
mp.add_forced_key_binding("=", "ytlite-vol-eq", function() change_volume(5) end, {repeatable = true})
mp.add_forced_key_binding("-", "ytlite-vol-minus", function() change_volume(-5) end, {repeatable = true})
mp.add_forced_key_binding("0", "ytlite-vol-0", function() change_volume(5) end, {repeatable = true})
mp.add_forced_key_binding("9", "ytlite-vol-9", function() change_volume(-5) end, {repeatable = true})
mp.add_forced_key_binding("m", "ytlite-mute", toggle_mute)

-- Velocidade limpa em passos de 0.25x até 3.00x + presets na tecla C
mp.add_forced_key_binding("]", "ytlite-speed-up", function() step_speed(0.25) end, {repeatable = true})
mp.add_forced_key_binding("[", "ytlite-speed-down", function() step_speed(-0.25) end, {repeatable = true})
mp.add_forced_key_binding("BS", "ytlite-speed-reset", function() set_speed(1.0) end)
mp.add_forced_key_binding("c", "ytlite-speed-cycle", cycle_speed_preset)

-- Extras: PiP, Normalizador de Voz, Loop A-B, Legendas
mp.add_forced_key_binding("t", "ytlite-pip", toggle_pip)
mp.add_forced_key_binding("n", "ytlite-voice-norm", toggle_voice_norm)
mp.add_forced_key_binding("b", "ytlite-ab-loop", toggle_ab_loop)
mp.add_forced_key_binding("v", "ytlite-sub-vis", toggle_sub_visibility)

-- Controles de replay, loop, info e saída limpa sem watch_later
mp.add_forced_key_binding("r", "ytlite-replay", replay_current)
mp.add_forced_key_binding("l", "ytlite-loop-file", toggle_file_loop)
mp.add_forced_key_binding("L", "ytlite-loop-playlist", toggle_playlist_loop)
mp.add_forced_key_binding("P", "ytlite-playlist-info", show_playlist_info)
mp.add_forced_key_binding("ENTER", "ytlite-enter-replay", on_enter_key)
mp.add_forced_key_binding("SPACE", "ytlite-space-replay", on_space_key)
mp.add_forced_key_binding("Q", "ytlite-clean-quit", function()
    mp.commandv("quit")
end)
