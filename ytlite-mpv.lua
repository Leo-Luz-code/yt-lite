-- ytlite-mpv.lua: barra clicável integrada ao mpv + atalhos de volume, velocidade (até 3x),
-- PiP, normalizador de voz, loop A-B, legendas, screenshot limpo, sleep timer e playlist.

local mp = require("mp")
local utils = require("mp.utils")

local SPEED_PRESETS = {1.0, 1.25, 1.5, 2.0, 2.5, 3.0}
local NORM_AF = "@norm:lavfi=[dynaudnorm=f=150:g=15]"
local IS_WIN = package.config:sub(1, 1) == "\\"

local pip_on = false
local sub_mode = "off" -- off | pt | en | on
local sleep_remaining = 0
local sleep_timer = nil

-- Estado da barra clicável (OSD ASS)
local osd_overlay = mp.create_osd_overlay("ass-events")
local bar_visible = false
local bar_pinned = false
local bar_buttons = {}
local hovered_id = nil
local hide_timer = nil
local click_bound = false

local function is_file_loop_on()
    local v = mp.get_property("loop-file")
    return v == "inf" or v == "force"
end

local function is_playlist_loop_on()
    local v = mp.get_property("loop-playlist")
    return v == "inf" or v == "force"
end

local function is_voice_norm_on()
    local af_str = mp.get_property("af", "") or ""
    return string.find(af_str, "norm", 1, true) ~= nil
end

local function ab_loop_state()
    local a = mp.get_property("ab-loop-a", "no")
    local b = mp.get_property("ab-loop-b", "no")
    if a ~= "no" and b == "no" then
        return "a"
    elseif a ~= "no" and b ~= "no" then
        return "ab"
    end
    return "off"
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

local function render_bar() end -- forward declaration

local function set_speed(val)
    local clamped = math.max(0.25, math.min(3.0, math.floor(val * 100 + 0.5) / 100))
    mp.set_property_number("speed", clamped)
    mp.osd_message(string.format("Velocidade: %.2fx", clamped), 1.6)
    if bar_visible then render_bar() end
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
        mp.osd_message("Mini-Player (PiP): ATIVADO", 1.8)
    else
        mp.set_property_bool("ontop", false)
        mp.set_property_bool("window-maximized", true)
        mp.osd_message("Janela Normal", 1.8)
    end
    if bar_visible then render_bar() end
end

local function toggle_voice_norm()
    mp.commandv("af", "toggle", NORM_AF)
    if is_voice_norm_on() then
        mp.osd_message("Normalizador de Voz: ATIVADO", 1.8)
    else
        mp.osd_message("Normalizador de Voz: DESATIVADO", 1.8)
    end
    if bar_visible then render_bar() end
end

local function toggle_ab_loop()
    mp.commandv("ab-loop")
    local st = ab_loop_state()
    if st == "a" then
        mp.osd_message("Loop A-B: Ponto A marcado", 1.8)
    elseif st == "ab" then
        mp.osd_message("Loop A-B: ATIVO", 1.8)
    else
        mp.osd_message("Loop A-B: DESATIVADO", 1.8)
    end
    if bar_visible then render_bar() end
end

local function toggle_sub_visibility()
    local vis = not mp.get_property_bool("sub-visibility", true)
    mp.set_property_bool("sub-visibility", vis)
    sub_mode = vis and "on" or "off"
    mp.osd_message(vis and "Legendas: VISIVEIS" or "Legendas: OCULTAS", 1.6)
    if bar_visible then render_bar() end
end

local function find_sub_track_id(lang_prefix)
    local tracks = mp.get_property_native("track-list", {}) or {}
    for _, tr in ipairs(tracks) do
        if tr.type == "sub" then
            local lang = string.lower(tostring(tr.lang or ""))
            if string.sub(lang, 1, #lang_prefix) == lang_prefix then
                return tr.id
            end
        end
    end
    return nil
end

local function cycle_sub_mode()
    local has_pt = find_sub_track_id("pt") ~= nil
    local has_en = find_sub_track_id("en") ~= nil
    if not has_pt and not has_en then
        toggle_sub_visibility()
        return
    end

    if sub_mode == "off" then
        local tid = find_sub_track_id("pt")
        if tid then
            mp.set_property_number("sid", tid)
            mp.set_property_bool("sub-visibility", true)
            sub_mode = "pt"
            mp.osd_message("Legendas: PT", 1.6)
        else
            local en_id = find_sub_track_id("en")
            mp.set_property_number("sid", en_id)
            mp.set_property_bool("sub-visibility", true)
            sub_mode = "en"
            mp.osd_message("Legendas: EN", 1.6)
        end
    elseif sub_mode == "pt" then
        local en_id = find_sub_track_id("en")
        if en_id then
            mp.set_property_number("sid", en_id)
            mp.set_property_bool("sub-visibility", true)
            sub_mode = "en"
            mp.osd_message("Legendas: EN", 1.6)
        else
            mp.set_property_bool("sub-visibility", false)
            sub_mode = "off"
            mp.osd_message("Legendas: OFF", 1.6)
        end
    else
        mp.set_property_bool("sub-visibility", false)
        sub_mode = "off"
        mp.osd_message("Legendas: OFF", 1.6)
    end
    if bar_visible then render_bar() end
end

local function get_screenshot_dir()
    local home = os.getenv("HOME") or os.getenv("USERPROFILE") or "."
    local pics = utils.join_path(home, "Pictures")
    local base = utils.file_info(pics) and pics or utils.join_path(home, "Downloads")
    if not utils.file_info(base) then
        base = home
    end
    local target = utils.join_path(base, "YT-Lite")
    if not utils.file_info(target) then
        if IS_WIN then
            mp.command_native({
                name = "subprocess",
                args = {"cmd", "/c", "mkdir", target},
                playback_only = false,
                detach = false,
            })
        else
            mp.command_native({
                name = "subprocess",
                args = {"mkdir", "-p", target},
                playback_only = false,
                detach = false,
            })
        end
    end
    return target
end

local function take_clean_screenshot()
    local shot_dir = get_screenshot_dir()
    mp.set_property("screenshot-directory", shot_dir)
    mp.set_property("screenshot-template", "ytlite-%tY%tm%td-%tH%tM%tS-%n")
    local ok = mp.commandv("screenshot", "video")
    if ok then
        mp.osd_message("Print salvo em " .. shot_dir, 2.2)
    else
        mp.osd_message("Nao foi possivel capturar frame (modo so audio?).", 2.0)
    end
end

local function stop_sleep_timer()
    if sleep_timer then
        sleep_timer:kill()
        sleep_timer = nil
    end
    sleep_remaining = 0
end

local function cycle_sleep_timer()
    local rem_min = sleep_remaining / 60
    local next_min = 15
    if rem_min > 0 and rem_min <= 15 then
        next_min = 30
    elseif rem_min > 15 and rem_min <= 30 then
        next_min = 60
    elseif rem_min > 30 then
        next_min = 0
    end

    stop_sleep_timer()
    if next_min <= 0 then
        mp.osd_message("Sleep Timer: cancelado", 1.6)
    else
        sleep_remaining = next_min * 60
        mp.osd_message(string.format("Sleep Timer: %d min", next_min), 1.8)
        sleep_timer = mp.add_periodic_timer(1, function()
            sleep_remaining = sleep_remaining - 1
            if sleep_remaining <= 0 then
                stop_sleep_timer()
                mp.osd_message("Sleep Timer: encerrando...", 1.0)
                mp.add_timeout(0.25, function() mp.commandv("quit") end)
                return
            end
            if bar_visible then
                render_bar()
            end
        end)
    end
    if bar_visible then render_bar() end
end

local function show_end_prompt()
    local loop_txt = is_file_loop_on() and "ON" or "OFF"
    local spd = mp.get_property_number("speed", 1.0)
    local msg = string.format(
        "Fim do video (%.2fx)\n[R]/[Enter] Repetir  |  [L] Loop: %s  |  [Q] Fechar\n[Tab] Barra de controles  |  [↑/↓ ou Scroll] Volume  |  [[ / ] ou C] Velocidade",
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
    mp.osd_message("Repetindo do inicio...", 2)
end

local function toggle_file_loop()
    if is_file_loop_on() then
        mp.set_property("loop-file", "no")
        mp.osd_message("Loop do video: DESATIVADO", 2.5)
    else
        mp.set_property("loop-file", "inf")
        if mp.get_property_bool("eof-reached") then
            mp.commandv("seek", "0", "absolute")
            mp.set_property_bool("pause", false)
            mp.osd_message("Loop do video: ATIVADO (reiniciando...)", 2.5)
        else
            mp.osd_message("Loop do video: ATIVADO", 2.5)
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
                "Playlist [%d/%d] • %.2fx • Vol %d%% • Loop: %s\n%s\n[Tab] Barra  [T] PiP  [N] Voz  [B] A-B  [V] Legenda  |  [< / >] Faixas",
                pos, count, spd, vol, loop_txt, title
            ),
            4
        )
    else
        mp.osd_message(
            string.format(
                "%.2fx • Vol %d%% • Loop: %s • [R] Repetir  [L] Loop\n%s\n[Tab] Barra  [T] PiP  [N] Voz  [B] A-B  [V] Legenda  |  [↑/↓/Scroll] Vol",
                spd, vol, loop_txt, title
            ),
            3.5
        )
    end
end

-- ============================================================================
-- Barra clicável OSD/ASS (topo da janela — não conflita com o OSC inferior)
-- ============================================================================
local function ass_rect(x, y, w, h, r)
    r = math.min(r or 6, math.floor(w / 2), math.floor(h / 2))
    local x2 = x + w
    local y2 = y + h
    return string.format(
        "m %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d %d %d %d %d",
        x + r, y,
        x2 - r, y,
        x2, y, x2, y, x2, y + r,
        x2, y2 - r,
        x2, y2, x2, y2, x2 - r, y2,
        x + r, y2,
        x, y2, x, y2, x, y2 - r,
        x, y + r,
        x, y, x, y, x + r, y
    )
end

local function build_button_specs()
    local cur_spd = mp.get_property_number("speed", 1.0)
    local ab_st = ab_loop_state()
    local ab_lbl = "A-B"
    if ab_st == "a" then ab_lbl = "A..." elseif ab_st == "ab" then ab_lbl = "A-B*" end

    local sub_vis = mp.get_property_bool("sub-visibility", true)
    local cc_lbl = "CC: OFF"
    local cc_active = false
    if sub_vis and sub_mode ~= "off" then
        cc_lbl = "CC: " .. string.upper(sub_mode)
        cc_active = true
    end

    local timer_lbl = "Timer"
    local timer_active = sleep_remaining > 0
    if timer_active then
        local m = math.floor(sleep_remaining / 60)
        local s = sleep_remaining % 60
        timer_lbl = string.format("%d:%02d", m, s)
    end

    local specs = {
        { id = "spd_down", label = "-", w = 28, active = false, action = function() step_speed(-0.25) end },
        { id = "spd_val", label = string.format("%.2fx", cur_spd), w = 54, active = false, muted = false, action = function() set_speed(1.0) end },
        { id = "spd_up", label = "+", w = 28, active = false, action = function() step_speed(0.25) end },
    }
    for _, p in ipairs(SPEED_PRESETS) do
        local lbl = (p == math.floor(p)) and string.format("%dx", p) or string.format("%gx", p)
        local active = math.abs(cur_spd - p) < 0.01
        table.insert(specs, {
            id = "spd_" .. lbl,
            label = lbl,
            w = (#lbl >= 4) and 48 or 34,
            active = active,
            action = function() set_speed(p) end,
        })
    end

    table.insert(specs, { id = "_gap", w = 10 })
    table.insert(specs, { id = "pip", label = "PiP", w = 42, active = pip_on, action = toggle_pip })
    table.insert(specs, { id = "cc", label = cc_lbl, w = 68, active = cc_active, action = cycle_sub_mode })
    table.insert(specs, { id = "norm", label = "Voz", w = 42, active = is_voice_norm_on(), action = toggle_voice_norm })
    table.insert(specs, { id = "ab", label = ab_lbl, w = 48, active = (ab_st ~= "off"), action = toggle_ab_loop })
    table.insert(specs, { id = "print", label = "Print", w = 50, active = false, action = take_clean_screenshot })
    table.insert(specs, { id = "timer", label = timer_lbl, w = 56, active = timer_active, action = cycle_sleep_timer })

    return specs
end

local function update_click_binding(should_bind)
    if should_bind and not click_bound then
        mp.add_forced_key_binding("MBTN_LEFT", "ytlite-osd-click", function()
            for _, b in ipairs(bar_buttons) do
                if b.id == hovered_id and b.action then
                    b.action()
                    return
                end
            end
        end)
        click_bound = true
    elseif not should_bind and click_bound then
        mp.remove_key_binding("ytlite-osd-click")
        click_bound = false
    end
end

render_bar = function()
    if not bar_visible then
        osd_overlay:remove()
        bar_buttons = {}
        hovered_id = nil
        update_click_binding(false)
        return
    end

    local w, h = mp.get_osd_size()
    if not w or not h or w <= 0 or h <= 0 then
        return
    end

    osd_overlay.res_x = w
    osd_overlay.res_y = h

    local specs = build_button_specs()
    local btn_h = 26
    local gap = 4
    local pad_x = 10
    local pad_y = 6
    local font_sz = 13

    -- Quebra em 2 linhas se a janela for estreita (< 800px)
    local rows = {}
    if w < 800 then
        local r1, r2 = {}, {}
        local in_r2 = false
        for _, sp in ipairs(specs) do
            if sp.id == "_gap" then
                in_r2 = true
            elseif in_r2 then
                table.insert(r2, sp)
            else
                table.insert(r1, sp)
            end
        end
        rows = { r1, r2 }
    else
        rows = { specs }
    end

    local max_row_w = 0
    local row_widths = {}
    for ri, row in ipairs(rows) do
        local rw = 0
        for i, sp in ipairs(row) do
            rw = rw + sp.w
            if i < #row then rw = rw + gap end
        end
        row_widths[ri] = rw
        if rw > max_row_w then max_row_w = rw end
    end

    local panel_w = max_row_w + pad_x * 2
    local panel_h = #rows * btn_h + (#rows - 1) * gap + pad_y * 2
    local panel_x = math.max(8, math.floor((w - panel_w) / 2))
    local panel_y = 14

    local lines = {}
    -- Fundo translúcido da barra
    table.insert(lines, string.format(
        "{\\an7\\pos(0,0)\\p1\\bord1\\shad0\\1c&H201814&\\1a&H28&\\3c&H3F312C&\\3a&H40&}%s{\\p0}",
        ass_rect(panel_x, panel_y, panel_w, panel_h, 10)
    ))

    local new_buttons = {}
    local cur_y = panel_y + pad_y
    for ri, row in ipairs(rows) do
        local cur_x = panel_x + pad_x + math.floor((max_row_w - row_widths[ri]) / 2)
        for _, sp in ipairs(row) do
            if sp.id ~= "_gap" then
                local is_hov = (sp.id == hovered_id)
                local bg = "&H312622&"
                local border = "&H3F312C&"
                local fg = "&HF7F1EE&"
                if sp.active then
                    bg = is_hov and "&H3636EC&" or "&H4444EF&"
                    border = "&H4444EF&"
                    fg = "&HFFFFFF&"
                elseif is_hov then
                    bg = "&H4F3D36&"
                    border = "&H695046&"
                end

                table.insert(lines, string.format(
                    "{\\an7\\pos(0,0)\\p1\\bord1\\shad0\\1c%s\\1a&H18&\\3c%s\\3a&H20&}%s{\\p0}",
                    bg, border, ass_rect(cur_x, cur_y, sp.w, btn_h, 6)
                ))
                table.insert(lines, string.format(
                    "{\\an5\\pos(%d,%d)\\fs%d\\bord0\\shad0\\b%d\\1c%s}%s",
                    math.floor(cur_x + sp.w / 2),
                    math.floor(cur_y + btn_h / 2),
                    font_sz,
                    sp.active and 1 or 0,
                    fg,
                    sp.label
                ))

                table.insert(new_buttons, {
                    id = sp.id,
                    x1 = cur_x,
                    y1 = cur_y,
                    x2 = cur_x + sp.w,
                    y2 = cur_y + btn_h,
                    action = sp.action,
                })
            end
            cur_x = cur_x + sp.w + gap
        end
        cur_y = cur_y + btn_h + gap
    end

    bar_buttons = new_buttons
    osd_overlay.data = table.concat(lines, "\n")
    osd_overlay:update()
end

local function hide_bar()
    bar_visible = false
    if hide_timer then
        hide_timer:kill()
        hide_timer = nil
    end
    render_bar()
end

local function reset_hide_timer()
    if hide_timer then
        hide_timer:kill()
        hide_timer = nil
    end
    if bar_pinned or hovered_id ~= nil then
        return
    end
    hide_timer = mp.add_timeout(2.8, function()
        hide_timer = nil
        if not bar_pinned and hovered_id == nil then
            bar_visible = false
            render_bar()
        end
    end)
end

local function show_bar()
    bar_visible = true
    render_bar()
    reset_hide_timer()
end

local function toggle_bar_pin()
    bar_pinned = not bar_pinned
    if bar_pinned then
        bar_visible = true
        if hide_timer then hide_timer:kill(); hide_timer = nil end
        render_bar()
    else
        hide_bar()
    end
end

mp.observe_property("mouse-pos", "native", function(_, pos)
    if not pos then return end
    local mx, my = pos.x, pos.y
    if not mx or not my then return end

    -- Não ativa só porque o mouse está fora da janela
    if pos.hover == false then
        if hovered_id ~= nil then
            hovered_id = nil
            update_click_binding(false)
            if bar_visible then render_bar() end
        end
        return
    end

    local new_hov = nil
    if bar_visible then
        for _, b in ipairs(bar_buttons) do
            if mx >= b.x1 and mx <= b.x2 and my >= b.y1 and my <= b.y2 then
                new_hov = b.id
                break
            end
        end
    end

    local hov_changed = (new_hov ~= hovered_id)
    hovered_id = new_hov
    update_click_binding(hovered_id ~= nil)

    if not bar_visible then
        show_bar()
    else
        if hov_changed then
            render_bar()
        end
        reset_hide_timer()
    end
end)

-- Mantém a barra sincronizada quando propriedades mudam via atalho ou IPC
for _, prop in ipairs({"osd-width", "osd-height", "speed", "af", "ab-loop-a", "ab-loop-b", "sub-visibility"}) do
    mp.observe_property(prop, "native", function()
        if bar_visible then render_bar() end
    end)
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

-- Mostrar / fixar barra clicável
mp.add_forced_key_binding("TAB", "ytlite-bar-toggle", toggle_bar_pin)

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
