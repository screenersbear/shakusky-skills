--[[
Make Highlight Reel

Asks how long the reel should be (15 seconds to 5 minutes, or no limit) and how long each shot
should be (automatic, or 1 to 5 seconds), then builds "<timeline> - Highlight 30s" (or 2m, etc.)
from the clips on video track V1 of the current timeline:
  - groups the clips into scenes (a long pause between recordings, or a change of place/look),
  - skips dead footage (same checks as Cut Bad Footage), so it works on raw or already-cut timelines,
  - scores short moments (sharp, steady, someone in shot, some action),
  - mixes shot sizes: within each scene it takes close-ups, medium shots and wides in turn
    (and shots with no one in them), as long as that doesn't mean a clearly weaker moment,
  - shares the time equally between scenes; a scene without enough good, different-looking
    moments gives its share to the others,
  - avoids near-identical shots, and keeps the shots in shoot order. Long reels that run out of
    distinct moments fill up with similar-looking ones, and the summary says how many.
"No limit (trim)" makes "<timeline> - Highlight Trim" instead: all the usable footage except
repeats, in shoot order, each piece at its own length. Dead footage goes (as in Cut Bad Footage);
a moment that looks like a better one already kept, at the same shot size, is a repeat and goes; a
picture that holds for longer than 6 seconds keeps its best 6 (trim_max_seconds in settings.txt).
Stretches with someone talking stay whole, since there's no telling what's said without
transcribing. A green clip stays whole; a green marker keeps the moment it's in.
Each shot's clip is coloured by the scene it came from. Everything the reel left out goes into a
second timeline, "<reel> - Left Out" (the rest of each clip, in order, coloured the same way;
leftover slivers under half a second are skipped). The last choices are remembered.

To make sure something is in the reel, mark it green before running this: a green marker on a
moment (on the timeline ruler, on the clip, or on the clip in the media pool) puts that moment
in, centred on the marker; a clip coloured green puts in its best moment. Marked shots go in
even over dead footage and count toward their scene's share.

The original timeline is left as it is. The analysis runs in the "deadfootage" helper (Apple
Vision, so this one is Mac only), installed with Cut Bad Footage.
--]]

local WINDOWS = package.config:sub(1, 1) == "\\"
local TOOL_DIR = (os.getenv("HOME") or "") .. "/Library/Application Support/Dead Footage Tools"
local ANALYZER = TOOL_DIR .. "/deadfootage"
local JOB = TOOL_DIR .. "/highlight-job.tsv"
local RESULT = TOOL_DIR .. "/highlight-result.tsv"
local LOG = TOOL_DIR .. "/highlight-last-run.log"
local CHOICE = TOOL_DIR .. "/highlight-choice.txt"   -- the last answers, offered first next time
local KEEP = "Green"                                  -- marker / clip colour that means "must be in the reel"
local CLIP_MARKERS_FROM_IN_POINT = true               -- timeline clip markers count frames from the clip's in point
local HOW_TO_MARK = "To make sure something is in the reel, mark it green, then run Make Highlight Reel again.\n\n"
    .. "A whole clip: right-click it on the timeline > Clip Color > Green. Its best moment goes in.\n\n"
    .. "One moment: put the playhead on it and press M to add a marker, then double-click the marker and "
    .. "set its color to Green. That moment goes in, centred on the marker.\n\n"
    .. "Green markers on clips in the media pool or source viewer count too. Other colours are ignored."
local REEL_LENGTHS = { { 15, "15 seconds" }, { 30, "30 seconds" }, { 45, "45 seconds" }, { 60, "1 minute" },
    { 90, "1.5 minutes" }, { 120, "2 minutes" }, { 180, "3 minutes" }, { 240, "4 minutes" }, { 300, "5 minutes" },
    { "trim", "No limit (trim)" } } -- keep new lengths before this one: the last answer is saved by number
local SHOT_LENGTHS = { { false, "Automatic" }, { 1, "1 second" }, { 1.5, "1.5 seconds" }, { 2, "2 seconds" },
    { 2.5, "2.5 seconds" }, { 3, "3 seconds" }, { 4, "4 seconds" }, { 5, "5 seconds" } }
-- Clip colours for the scenes, in order. No green (or green-looking lime / olive): green means
-- "must be in the reel", and the reel may be run through this again.
local SCENE_COLORS = { "Blue", "Orange", "Purple", "Yellow", "Teal", "Pink", "Tan", "Navy", "Apricot", "Violet",
    "Brown", "Beige" }
local function scene_color(scene) return SCENE_COLORS[(scene - 1) % #SCENE_COLORS + 1] end
local MIN_LEFTOVER_SECONDS = 0.5 -- bits between shots shorter than this stay out of the Left Out timeline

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
    run_helper("alert " .. shell_quote("Make Highlight Reel") .. " " .. shell_quote(message))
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

-- "45s", "1m", "1m30s"
local function length_text(seconds)
    if seconds < 60 then return string.format("%gs", seconds) end
    local m, rest = math.floor(seconds / 60), seconds % 60
    return rest > 0 and string.format("%dm%02ds", m, rest) or string.format("%dm", m)
end

local function menu(label, choices, selected)
    local options = {}
    for i, c in ipairs(choices) do table.insert(options, (i == selected and "*" or "") .. c[2]) end
    return label .. "=" .. table.concat(options, "|")
end

local function get_resolve()
    if resolve then return resolve end
    local ok, app = pcall(function() return Resolve() end)
    if ok and app then return app end
    if bmd and bmd.scriptapp then return bmd.scriptapp("Resolve") end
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
        print("Make Highlight Reel is Mac only for now.")
        return
    end
    if not file_exists(ANALYZER) then
        print("Make Highlight Reel isn't installed yet: run the installer, then try again.")
        return
    end
    local app = get_resolve()
    local project = app and app:GetProjectManager():GetCurrentProject()
    local timeline = project and project:GetCurrentTimeline()
    if not timeline then
        alert("Open the timeline you want a highlight reel from, then run this again.")
        return
    end
    local name = timeline:GetName()


    -- The clips on V1, in order, with the part of each file the timeline uses, and anything marked
    -- to keep: green markers (timeline, clip or media pool clip) and green clips.
    local timeline_fps = tonumber(timeline:GetSetting("timelineFrameRate"))
    local timeline_start = timeline:GetStartFrame()
    local function green_frames(markers)
        local frames = {}
        for frame, m in pairs(markers or {}) do
            if type(m) == "table" and m.color == KEEP then table.insert(frames, tonumber(frame)) end
        end
        return frames
    end
    local ruler_marks = green_frames(timeline:GetMarkers())
    local marked_count, kept_clips = 0, 0
    local clips = {}
    local items = {}
    for _, item in ipairs(timeline:GetItemListInTrack("video", 1) or {}) do table.insert(items, item) end
    table.sort(items, function(a, b) return a:GetStart() < b:GetStart() end)
    for _, item in ipairs(items) do
        local mpi = item:GetMediaPoolItem()
        local path = mpi and mpi:GetClipProperty("File Path") or ""
        local is_video = mpi and (mpi:GetClipProperty("Video Codec") or "") ~= ""
            and not (mpi:GetClipProperty("Type") or ""):find("Still")
        if path ~= "" and is_video then
            local fps = tonumber(mpi:GetClipProperty("FPS")) or timeline_fps or 24
            local ratio = timeline_fps and fps / timeline_fps or 1
            -- Source frames from the clip's left offset (see Cut Bad Footage for why).
            local first = math.floor((item:GetLeftOffset(true) or 0) * ratio + 0.5)
            local last = first + math.floor(item:GetDuration() * ratio + 0.5)
            local clip = { mpi = mpi, path = path, name = item:GetName(), fps = fps, first = first, last = last, marks = {} }
            -- Marked moments as source frames; only the part of the clip on the timeline counts.
            local offset = item:GetStart() - timeline_start
            local function mark(source_frame)
                if source_frame >= first and source_frame < last then table.insert(clip.marks, source_frame) end
            end
            for _, f in ipairs(ruler_marks) do
                if f >= offset and f < offset + item:GetDuration() then mark(first + math.floor((f - offset) * ratio + 0.5)) end
            end
            for _, f in ipairs(green_frames(item:GetMarkers())) do
                mark(CLIP_MARKERS_FROM_IN_POINT and first + math.floor(f * ratio + 0.5) or f)
            end
            for _, f in ipairs(green_frames(mpi:GetMarkers())) do mark(f) end
            clip.keep = item:GetClipColor() == KEEP
            marked_count = marked_count + #clip.marks
            if clip.keep then kept_clips = kept_clips + 1 end
            table.insert(clips, clip)
        end
    end
    if #clips == 0 then
        alert("There are no video clips on track V1 of \"" .. name .. "\".")
        return
    end

    -- Ask for the reel and shot lengths, starting from last time's answers.
    local last_reel, last_shot = 1, 1
    local f = io.open(CHOICE, "r")
    if f then
        last_reel, last_shot = (f:read("*l") or ""):match("^(%d+) (%d+)$")
        last_reel, last_shot = tonumber(last_reel) or 1, tonumber(last_shot) or 1
        f:close()
    end
    -- The question doubles as a reminder to mark must-haves, and says what's marked already.
    local marked_text = "Nothing is marked green yet."
    if marked_count + kept_clips > 0 then
        marked_text = string.format("Marked green so far: %d moment%s and %d clip%s. These will be in the reel.",
            marked_count, marked_count == 1 and "" or "s", kept_clips, kept_clips == 1 and "" or "s")
    end
    local answers, pressed = {}, nil
    for _, line in ipairs(run_helper("form " .. shell_quote("Make Highlight Reel") .. " "
        .. shell_quote("Highlight reel from \"" .. name .. "\".\n\nAnything you must keep? Mark it green first "
            .. "(a green clip, or a green marker on a moment).\n" .. marked_text
            .. "\n\nNo limit (trim) keeps all the usable footage except repeats; the shot length doesn't apply to it.") .. " "
        .. shell_quote(menu("Reel length", REEL_LENGTHS, last_reel)) .. " "
        .. shell_quote(menu("Each shot", SHOT_LENGTHS, last_shot)) .. " "
        .. shell_quote("button:Mark green first"))) do
        local n = tonumber(line:match("^%d+$"))
        if n then table.insert(answers, n) end
        pressed = pressed or line:match("^pressed:(.+)$")
    end
    if pressed then
        alert(HOW_TO_MARK)
        return
    end
    local reel_choice, shot_choice = REEL_LENGTHS[answers[1] or 0], SHOT_LENGTHS[answers[2] or 0]
    if not reel_choice or not shot_choice then return end
    f = io.open(CHOICE, "w")
    if f then
        f:write(answers[1], " ", answers[2], "\n")
        f:close()
    end
    local seconds, shot_seconds = reel_choice[1], shot_choice[1]
    local trim = seconds == "trim" -- no length: everything usable except repeats
    if trim then shot_seconds = false end
    log("Timeline: %s, reel of %s%s", name, reel_choice[2], trim and "" or (", shots " .. shot_choice[2]))

    -- Plan the reel (the helper shows its own progress window with a Cancel button).
    os.remove(RESULT)
    local job = io.open(JOB, "w")
    for id, c in ipairs(clips) do
        local marks = c.keep and { "keep" } or {}
        for _, f in ipairs(c.marks) do table.insert(marks, string.format("%.4f", f / c.fps)) end
        job:write(id, "\t", c.path, "\t", string.format("%.4f\t%.4f", c.first / c.fps, c.last / c.fps), "\t",
            table.concat(marks, ","), "\n")
    end
    if marked_count + kept_clips > 0 then log("Marked to keep: %d moments, %d clips", marked_count, kept_clips) end
    job:close()
    run_helper("highlight " .. shell_quote(JOB) .. " " .. shell_quote(RESULT) .. " " .. tostring(seconds) .. " "
        .. (shot_seconds and tostring(shot_seconds) or "auto") .. " --ui")
    if not file_exists(RESULT) then
        log("Stopped before finishing; nothing was changed.")
        save_log()
        return
    end
    local scenes, shots, problems, relaxed, target, dropped, cut = {}, {}, {}, 0, 0, 0, nil
    for line in io.lines(RESULT) do
        local f = split_tabs(line)
        if f[1] == "SCENE" then
            table.insert(scenes, { wanted = tonumber(f[3]), got = tonumber(f[4]), clips = f[5] })
        elseif f[1] == "SHOT" then
            table.insert(shots, { clip = clips[tonumber(f[2])], start = tonumber(f[3]), stop = tonumber(f[4]),
                scene = tonumber(f[5]), score = f[6], face = f[7] == "face", marked = f[8] == "marked",
                size = (f[9] and f[9] ~= "-") and f[9] or nil })
        elseif f[1] == "PROBLEM" then
            table.insert(problems, f[2])
        elseif f[1] == "RELAXED" then
            relaxed = tonumber(f[2]) or 0
        elseif f[1] == "TARGET" then
            target = tonumber(f[2]) or 0
        elseif f[1] == "MARKED_DROPPED" then
            dropped = tonumber(f[2]) or 0
        elseif f[1] == "TRIM" then
            cut = { timeline = tonumber(f[2]) or 0, dead = tonumber(f[3]) or 0, repeats = tonumber(f[4]) or 0,
                repeat_seconds = tonumber(f[5]) or 0, held = tonumber(f[6]) or 0, talking = tonumber(f[7]) or 0 }
        end
    end
    if #shots == 0 then
        alert("Couldn't find any usable moments in \"" .. name .. "\"."
            .. (#problems > 0 and ("\n\nCouldn't read: " .. table.concat(problems, ", ")) or ""))
        return
    end

    -- Build the reel. The reel's frames are shared out between the shots (a frame more or less each),
    -- so the total is exactly the length asked for.
    local title = name .. " - Highlight " .. (trim and "Trim" or length_text(seconds))
    if shot_seconds then title = title .. " (" .. length_text(shot_seconds) .. " shots)" end
    -- New timelines get the original's resolution.
    local function new_timeline(base)
        local tl = project:GetMediaPool():CreateEmptyTimeline(unique_timeline_name(project, base))
        if timeline:GetSetting("useCustomSettings") == "1" then
            tl:SetSetting("useCustomSettings", "1")
            tl:SetSetting("timelineResolutionWidth", timeline:GetSetting("timelineResolutionWidth"))
            tl:SetSetting("timelineResolutionHeight", timeline:GetSetting("timelineResolutionHeight"))
        end
        return tl
    end
    local reel = new_timeline(title)
    project:SetCurrentTimeline(reel)
    local reel_fps = tonumber(reel:GetSetting("timelineFrameRate")) or 24
    local reel_frames = trim and 0 or math.floor(seconds * reel_fps + 0.5)
    local slots = math.max(target, #shots)
    local function boundary(i) return math.floor(i * reel_frames / slots + 0.5) end
    local infos = {}
    for i, s in ipairs(shots) do
        local first = math.floor(s.start * s.clip.fps + 0.5)
        local frames = math.floor((boundary(i) - boundary(i - 1)) * s.clip.fps / reel_fps + 0.5)
        -- A marked clip shorter than a shot keeps its own length; a trim's pieces all do.
        local own = math.floor((s.stop - s.start) * s.clip.fps + 0.5)
        if trim or (s.marked and own < frames - 1) then frames = own end
        s.first = first
        -- endFrame is exclusive (the piece stops just before it).
        table.insert(infos, { mediaPoolItem = s.clip.mpi, startFrame = first, endFrame = first + frames })
    end
    project:GetMediaPool():AppendToTimeline(infos)
    local placed = {}
    for _, item in ipairs(reel:GetItemListInTrack("video", 1) or {}) do table.insert(placed, item) end
    table.sort(placed, function(a, b) return a:GetStart() < b:GetStart() end)
    if #placed ~= #shots then log("Warning: the reel has %d clips, expected %d", #placed, #shots) end
    local length = 0
    for i, item in ipairs(placed) do
        local s = shots[i]
        length = length + item:GetDuration()
        if s then
            if not item:SetClipColor(scene_color(s.scene)) then log("Warning: couldn't colour shot %d", i) end
            log("  %2d. scene %d (%s)  %s %.2f-%.2fs  score %s  %s%s%s", i, s.scene, scene_color(s.scene), s.clip.name,
                s.start, s.stop, s.score, s.size or "size ?", s.face and "  face" or "", s.marked and "  MARKED" or "")
        end
    end

    -- Everything the reel left out: the rest of each clip on V1, in order, coloured by scene like the reel.
    local scene_of = {}
    for i, sc in ipairs(scenes) do
        for id in (sc.clips or ""):gmatch("%d+") do scene_of[clips[tonumber(id)] or false] = i end
    end
    local used = {} -- per clip, the source frames each of its shots took
    for i, s in ipairs(shots) do
        used[s.clip] = used[s.clip] or {}
        table.insert(used[s.clip], { infos[i].startFrame, infos[i].endFrame })
    end
    local leftovers = {}
    for _, c in ipairs(clips) do
        local spans = used[c] or {}
        table.sort(spans, function(a, b) return a[1] < b[1] end)
        local min_piece = math.max(1, math.floor(MIN_LEFTOVER_SECONDS * c.fps + 0.5))
        local pos = c.first
        local function add(to)
            to = math.min(to, c.last)
            if to - pos >= min_piece then table.insert(leftovers, { clip = c, from = pos, to = to, scene = scene_of[c] }) end
        end
        for _, span in ipairs(spans) do
            add(span[1])
            pos = math.max(pos, span[2])
        end
        add(c.last)
    end
    local left_out, left_seconds = nil, 0
    if #leftovers > 0 then
        left_out = new_timeline(reel:GetName() .. " - Left Out")
        project:SetCurrentTimeline(left_out)
        local left_infos = {}
        for _, p in ipairs(leftovers) do
            table.insert(left_infos, { mediaPoolItem = p.clip.mpi, startFrame = p.from, endFrame = p.to })
        end
        project:GetMediaPool():AppendToTimeline(left_infos)
        local left_items = {}
        for _, item in ipairs(left_out:GetItemListInTrack("video", 1) or {}) do table.insert(left_items, item) end
        table.sort(left_items, function(a, b) return a:GetStart() < b:GetStart() end)
        if #left_items ~= #leftovers then log("Warning: Left Out has %d clips, expected %d", #left_items, #leftovers) end
        log("%s:", left_out:GetName())
        for i, item in ipairs(left_items) do
            local p = leftovers[i]
            if p and p.scene then item:SetClipColor(scene_color(p.scene)) end
            left_seconds = left_seconds + item:GetDuration() / (tonumber(left_out:GetSetting("timelineFrameRate")) or 24)
            if p then
                log("      %s %.2f-%.2fs%s", p.clip.name, p.from / p.clip.fps, p.to / p.clip.fps,
                    p.scene and string.format("  scene %d (%s)", p.scene, scene_color(p.scene)) or "")
            end
        end
        project:SetCurrentTimeline(reel)
    end

    local fps = tonumber(reel:GetSetting("timelineFrameRate")) or 24
    local any_marked = false
    for _, s in ipairs(shots) do any_marked = any_marked or s.marked end
    local lines = {}
    for i, sc in ipairs(scenes) do
        local text = string.format("Scene %d (%s): %d %s%s", i, scene_color(i), sc.got, trim and "piece" or "shot",
            sc.got == 1 and "" or "s")
        if sc.got < sc.wanted then
            -- A full reel with marked shots means the slot went to a marked shot elsewhere.
            text = text .. ((#placed >= target and any_marked) and " (gave a slot to marked shots)"
                or " (not enough different usable footage for " .. sc.wanted .. ")")
        end
        table.insert(lines, text)
    end
    local shot_length = shots[1].stop - shots[1].start
    local message
    if trim then
        message = string.format("Made \"%s\": %s long, %d pieces from %d scenes", reel:GetName(),
            length_text(math.floor(length / fps + 0.5)), #placed, #scenes)
        if cut and cut.timeline > 0 then
            message = message .. string.format(", out of %s on the timeline", length_text(math.floor(cut.timeline + 0.5)))
        end
        message = message .. ".\n\n" .. table.concat(lines, "\n")
        if cut then
            local taken = {}
            if cut.dead >= 0.5 then
                table.insert(taken, string.format("- %s of dead footage", length_text(math.floor(cut.dead + 0.5))))
            end
            if cut.repeats > 0 then
                table.insert(taken, string.format("- %s of repeats: %d moment%s that looked like a better one that's in",
                    length_text(math.floor(cut.repeat_seconds + 0.5)), cut.repeats, cut.repeats == 1 and "" or "s"))
            end
            if cut.held >= 0.5 then
                table.insert(taken, string.format("- %s where the picture held still for too long (each kept its best part)",
                    length_text(math.floor(cut.held + 0.5))))
            end
            if #taken > 0 then message = message .. "\n\nTaken out:\n" .. table.concat(taken, "\n") end
            if cut.talking > 0 then
                message = message .. string.format("\n\nKept whole because someone's talking: %d piece%s (repeated lines "
                    .. "can't be told apart without transcribing; Cut Dead Air tightens talking).",
                    cut.talking, cut.talking == 1 and "" or "s")
            end
        end
    else
        message = string.format("Made \"%s\": %s long, %d shots of %s from %d scenes.\n\n%s",
            reel:GetName(), length_text(math.floor(length / fps * 10 + 0.5) / 10), #placed, length_text(shot_length),
            #scenes, table.concat(lines, "\n"))
    end
    -- The mix of shot sizes, e.g. "Shot sizes: 5 close-ups, 6 medium, 4 wide, 1 with no one in it."
    local size_counts, size_parts = {}, {}
    for _, s in ipairs(shots) do if s.size then size_counts[s.size] = (size_counts[s.size] or 0) + 1 end end
    for _, size in ipairs({ { "close-up", "close-up", "close-ups" }, { "medium", "medium", "medium" },
        { "wide", "wide", "wide" }, { "no one", "with no one in it", "with no one in them" } }) do
        local n = size_counts[size[1]]
        if n then table.insert(size_parts, string.format("%d %s", n, n == 1 and size[2] or size[3])) end
    end
    if #size_parts > 0 then message = message .. "\n\nShot sizes: " .. table.concat(size_parts, ", ") .. "." end
    local marked_in = 0
    for _, s in ipairs(shots) do if s.marked then marked_in = marked_in + 1 end end
    if marked_in > 0 then
        message = message .. string.format("\n\nIncludes %d marked %s%s (listed in highlight-last-run.log).",
            marked_in, trim and "piece" or "shot", marked_in == 1 and "" or "s")
    end
    if dropped > 0 then
        message = message .. string.format("\n%d marked moments didn't fit in %s, so an even spread of them was used.",
            dropped, reel_choice[2])
    end
    if trim then
        -- a trim has no length to fill
    elseif #placed < target then
        message = message .. "\n\nThere wasn't enough usable footage for the full " .. reel_choice[2]
            .. ": try shorter shots, or add clips."
    elseif length / fps < seconds - 0.5 then
        message = message .. "\n\nA marked clip is shorter than a shot, so the reel is a little under " .. reel_choice[2] .. "."
    elseif relaxed > 0 then
        message = message .. string.format("\n\nTo fill %s, %d shots are similar-looking or weaker moments.",
            reel_choice[2], relaxed)
    end
    if left_out then
        message = message .. string.format("\n\nEverything left out (%s) is in \"%s\", in shoot order.",
            length_text(math.floor(left_seconds + 0.5)), left_out:GetName())
    end
    message = message .. "\n\nClips are coloured by scene. The camera sound is included: mute A1 to put music under it."
        .. "\nYour original timeline wasn't changed."
    if #problems > 0 then message = message .. "\n\nCouldn't read: " .. table.concat(problems, ", ") end
    alert(message)
end

main()
