--[[
Cut Dead Air from Timeline

Asks whether to cut silences only, or silences and "um"s, then listens to the clips on video
track V1 of the current timeline (their own camera sound) and builds two new timelines:

  "<timeline> - Dead Air - Tightened"          what's left, in order, with a marker at each cut
  "<timeline> - Dead Air - Removed (Review)"   everything that was cut, each piece marked with why

Found from the sound alone, no transcription: dead air is quiet relative to each clip's own
speech (a little is kept either side so words aren't clipped); an "um" is a voiced sound that
holds one pitch and tone for longer than a normal syllable. Clips without clear talking, or
without sound, are kept whole. The original timeline is left as it is and nothing is deleted.
The listening runs in the "deadfootage" helper (Mac only for now), installed with Cut Bad Footage.
--]]

local WINDOWS = package.config:sub(1, 1) == "\\"
local TOOL_DIR = (os.getenv("HOME") or "") .. "/Library/Application Support/Dead Footage Tools"
local ANALYZER = TOOL_DIR .. "/deadfootage"
local JOB = TOOL_DIR .. "/deadair-job.tsv"
local RESULT = TOOL_DIR .. "/deadair-result.tsv"
local LOG = TOOL_DIR .. "/deadair-last-run.log"

local log_lines = {}
local function log(fmt, ...)
    local line = string.format(fmt, ...)
    print(line)
    table.insert(log_lines, line)
end

local function save_log()
    local f = io.open(LOG, "w")
    if f then
        f:write(table.concat(log_lines, "\n"), "\n")
        f:close()
    end
end

local function shell_quote(s)
    return "'" .. s:gsub("'", "'\\''") .. "'"
end

local function run_helper(args)
    local pipe = io.popen(shell_quote(ANALYZER) .. " " .. args .. " 2>&1")
    local output = {}
    for line in pipe:lines() do
        print(line)
        table.insert(output, line)
    end
    pipe:close()
    return output
end

local function alert(message)
    log("%s", message)
    save_log()
    run_helper("alert " .. shell_quote("Cut Dead Air") .. " " .. shell_quote(message))
end

local function file_exists(path)
    local f = io.open(path, "r")
    if f then f:close() end
    return f ~= nil
end

local function split_tabs(line)
    local out = {}
    for field in (line .. "\t"):gmatch("([^\t]*)\t") do table.insert(out, field) end
    return out
end

local function seconds_text(s)
    if s >= 60 then return string.format("%dm%02ds", math.floor(s / 60), math.floor(s % 60)) end
    return string.format("%.1fs", s)
end

local function get_resolve()
    if resolve then return resolve end
    local ok, app = pcall(function() return Resolve() end)
    if ok and app then return app end
    if bmd and bmd.scriptapp then return bmd.scriptapp("Resolve") end
end

-- Resolve's lists can carry an extra count entry, so only the numbered entries are read.
local function timeline_items(timeline)
    local list = {}
    for _, item in ipairs(timeline:GetItemListInTrack("video", 1) or {}) do table.insert(list, item) end
    table.sort(list, function(a, b) return a:GetStart() < b:GetStart() end)
    return list
end

local function unique_timeline_name(project, base)
    local taken = {}
    for i = 1, project:GetTimelineCount() do taken[project:GetTimelineByIndex(i):GetName()] = true end
    local name, n = base, 2
    while taken[name] do
        name = base .. " " .. n
        n = n + 1
    end
    return name
end

local function main()
    if WINDOWS then
        print("Cut Dead Air is Mac only for now.")
        return
    end
    if not file_exists(ANALYZER) then
        print("Cut Dead Air isn't installed yet: run the installer, then try again.")
        return
    end
    local app = get_resolve()
    local project = app and app:GetProjectManager():GetCurrentProject()
    local timeline = project and project:GetCurrentTimeline()
    if not timeline then
        alert("Open the timeline you want tightened, then run this again.")
        return
    end
    local name = timeline:GetName()

    local answer
    for _, line in ipairs(run_helper("choose " .. shell_quote("Cut Dead Air") .. " "
        .. shell_quote("What should be cut from \"" .. name .. "\"?\n\nUms are found by sound, so the odd held note in background music can be caught too; everything cut goes to a review timeline.") .. " "
        .. shell_quote("Silences only") .. " " .. shell_quote("Silences and ums") .. " " .. shell_quote("Cancel"))) do
        answer = answer or tonumber(line:match("^%d+$"))
    end
    if answer ~= 1 and answer ~= 2 then return end
    local ums = answer == 2
    log("Timeline: %s (%s)", name, ums and "silences and ums" or "silences only")

    -- The clips on V1, with the part of each file the timeline uses (source frames, end exclusive).
    local timeline_fps = tonumber(timeline:GetSetting("timelineFrameRate"))
    local clips, not_media, paths, ids = {}, {}, {}, {}
    for _, item in ipairs(timeline_items(timeline)) do
        local mpi = item:GetMediaPoolItem()
        local path = mpi and mpi:GetClipProperty("File Path") or ""
        if path ~= "" then
            if not ids[path] then
                table.insert(paths, path)
                ids[path] = #paths
            end
            local clip = { mpi = mpi, path = path, id = ids[path], name = item:GetName(), fps = tonumber(mpi:GetClipProperty("FPS")) }
            local ratio = (clip.fps and timeline_fps) and clip.fps / timeline_fps or 1
            -- Start from the clip's left offset (see Cut Bad Footage for why), length from the timeline.
            clip.first = math.max(0, math.floor((item:GetLeftOffset(true) or 0) * ratio + 0.5))
            clip.last = clip.first + math.floor(item:GetDuration() * ratio + 0.5)
            table.insert(clips, clip)
        else
            table.insert(not_media, item:GetName())
        end
    end
    if #clips == 0 then
        alert("There are no clips on track V1 of \"" .. name .. "\".")
        return
    end

    -- Listen (the helper shows its own progress window with a Cancel button).
    os.remove(RESULT)
    local job = io.open(JOB, "w")
    for id, path in ipairs(paths) do job:write(id, "\t", path, "\n") end
    job:close()
    run_helper("deadair " .. shell_quote(JOB) .. " " .. shell_quote(RESULT) .. " " .. (ums and "ums" or "silences") .. " --ui")
    if not file_exists(RESULT) then
        log("Stopped before finishing; nothing was changed.")
        save_log()
        return
    end
    local results = {}
    for line in io.lines(RESULT) do
        local f = split_tabs(line)
        local id = tonumber(f[1])
        if f[2] == "OK" then
            results[id] = { cuts = {} }
        elseif f[2] == "CUT" and results[id] then
            table.insert(results[id].cuts, { start = tonumber(f[3]), stop = tonumber(f[4]), reason = f[5] })
        elseif f[2] == "NOSPEECH" then
            results[id] = { skip = "no clear talking" }
        elseif f[2] == "NOAUDIO" then
            results[id] = { skip = "no sound" }
        elseif f[2] == "ERROR" then
            results[id] = { skip = f[3] }
        end
    end

    -- Split each clip into kept pieces and cut pieces.
    local kept, cut, skipped = {}, {}, {}
    local cuts_waiting = {}
    for _, clip in ipairs(clips) do
        local r = results[clip.id] or { skip = "not checked" }
        local fps = clip.fps or timeline_fps or 24
        if r.skip then
            table.insert(skipped, clip.name .. " (" .. r.skip .. ")")
            table.insert(kept, { clip = clip, from = clip.first, to = clip.last, cuts_before = cuts_waiting })
            cuts_waiting = {}
        else
            local pos = clip.first
            for _, c in ipairs(r.cuts) do
                local from = math.max(pos, math.floor(c.start * fps + 0.5))
                local to = math.min(clip.last, math.floor(c.stop * fps + 0.5))
                if to - from >= 2 then -- a frame of silence isn't worth a cut
                    if from > pos then
                        table.insert(kept, { clip = clip, from = pos, to = from, cuts_before = cuts_waiting })
                        cuts_waiting = {}
                    end
                    local piece = { clip = clip, from = from, to = to, reason = c.reason }
                    table.insert(cut, piece)
                    table.insert(cuts_waiting, piece)
                    pos = to
                end
            end
            if clip.last > pos then
                table.insert(kept, { clip = clip, from = pos, to = clip.last, cuts_before = cuts_waiting })
                cuts_waiting = {}
            end
        end
    end

    local function seconds_of(pieces)
        local total = 0
        for _, p in ipairs(pieces) do total = total + (p.to - p.from) / (p.clip.fps or 24) end
        return total
    end
    local function count(reason)
        local n = 0
        for _, p in ipairs(cut) do if p.reason:find(reason) then n = n + 1 end end
        return n
    end
    local notes = {}
    if #skipped > 0 then table.insert(notes, "Kept whole: " .. table.concat(skipped, ", ")) end
    if #not_media > 0 then table.insert(notes, "Left out (not media files): " .. table.concat(not_media, ", ")) end
    local function finish(message)
        if #notes > 0 then message = message .. "\n\n" .. table.concat(notes, "\n") end
        alert(message)
    end
    if #cut == 0 then
        finish("Nothing to cut in \"" .. name .. "\", so no new timelines were made.")
        return
    end

    -- Build a timeline from pieces; returns it with its V1 items in order.
    local mismatches = 0
    local function build(title, pieces)
        local tl = project:GetMediaPool():CreateEmptyTimeline(unique_timeline_name(project, title))
        if timeline:GetSetting("useCustomSettings") == "1" then
            tl:SetSetting("useCustomSettings", "1")
            tl:SetSetting("timelineResolutionWidth", timeline:GetSetting("timelineResolutionWidth"))
            tl:SetSetting("timelineResolutionHeight", timeline:GetSetting("timelineResolutionHeight"))
        end
        project:SetCurrentTimeline(tl)
        local infos = {}
        for _, p in ipairs(pieces) do
            -- endFrame is exclusive (the piece stops just before it).
            table.insert(infos, { mediaPoolItem = p.clip.mpi, startFrame = p.from, endFrame = p.to })
        end
        project:GetMediaPool():AppendToTimeline(infos)
        local placed = timeline_items(tl)
        if #placed ~= #pieces then
            log("Warning: %s has %d clips, expected %d", tl:GetName(), #placed, #pieces)
            mismatches = mismatches + 1
        end
        for i, item in ipairs(placed) do
            local p = pieces[i]
            local ratio = (p and p.clip.fps and timeline_fps) and p.clip.fps / timeline_fps or 1
            local from = math.floor((item:GetLeftOffset(true) or 0) * ratio + 0.5)
            local length = math.floor(item:GetDuration() * ratio + 0.5)
            if not (p and math.abs(from - p.from) <= 1 and math.abs(length - (p.to - p.from)) <= 1) then
                mismatches = mismatches + 1
                log("  MISMATCH %s source %d +%d, expected %s +%s", item:GetName(), from, length, p and p.from or "?", p and (p.to - p.from) or "?")
            end
        end
        return tl, placed
    end
    local function describe(p)
        local fps = p.clip.fps or 24
        return string.format("%s %s-%s: %s", p.clip.name, seconds_text(p.from / fps), seconds_text(p.to / fps), p.reason)
    end
    local function colour(pieces)
        for _, p in ipairs(pieces) do if p.reason:find("um") then return "Red" end end
        return "Blue"
    end

    local tight, tight_items = build(name .. " - Dead Air - Tightened", kept)
    local tight_start = tight:GetStartFrame()
    for i, item in ipairs(tight_items) do
        local waiting = kept[i] and kept[i].cuts_before or {}
        if #waiting > 0 then
            local lines = {}
            for _, p in ipairs(waiting) do table.insert(lines, describe(p)) end
            tight:AddMarker(item:GetStart() - tight_start, colour(waiting), "Cut " .. seconds_text(seconds_of(waiting)),
                table.concat(lines, "\n"), 1)
        end
    end
    if #cuts_waiting > 0 and #tight_items > 0 then
        local lines = {}
        for _, p in ipairs(cuts_waiting) do table.insert(lines, describe(p)) end
        tight:AddMarker(tight_items[#tight_items]:GetEnd() - tight_start - 1, colour(cuts_waiting),
            "Cut " .. seconds_text(seconds_of(cuts_waiting)), table.concat(lines, "\n"), 1)
    end
    local review, review_items = build(name .. " - Dead Air - Removed (Review)", cut)
    local review_start = review:GetStartFrame()
    for i, item in ipairs(review_items) do
        local p = cut[i]
        if p then review:AddMarker(item:GetStart() - review_start, colour({ p }), p.reason, describe(p), item:GetDuration()) end
    end
    if mismatches > 0 then
        table.insert(notes, string.format("Warning: %d pieces didn't land where expected; details are in deadair-last-run.log.", mismatches))
    end

    local what = string.format("%d silences", count("silence"))
    if ums then what = what .. string.format(" and %d ums", count("um")) end
    finish(string.format(
        "Cut %s (%s) from \"%s\".\n\n\"%s\" is %s long (was %s).\n\"%s\" (now open) has every cut, marked with why: blue = silence, red = um.\n\nYour original timeline wasn't changed.",
        what, seconds_text(seconds_of(cut)), name, tight:GetName(), seconds_text(seconds_of(kept)),
        seconds_text(seconds_of(kept) + seconds_of(cut)), review:GetName()))
end

main()
