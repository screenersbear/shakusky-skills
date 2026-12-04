--[[
Cut Bad Footage from Timeline

Checks every clip on video track 1 of the current timeline for unusable stretches
(black / lens cap, blurry, shaky camera moves, blown out, camera left rolling,
damaged frames, accidental 1-second clips) and builds two new timelines:

  "<timeline> - Bad Cuts - Good"               the usable parts, in their original order,
                                              with a red marker wherever something was cut
  "<timeline> - Bad Cuts - Removed (Review)"   everything that was removed, each piece marked with why

Anything marked green is never cut: a clip coloured green stays whole, and a green marker on a
moment (on the timeline ruler, on the clip, or on the clip in the media pool) keeps whatever
would have been cut around it.

Long still shots with someone in them or talking (interviews, tripod portraits) are kept
(Mac only: the Windows helper can't tell). A tick box, "Expect long clips", keeps every long
still shot except ones of nothing (floor, wall); the last answer is offered first next time.

The original timeline is left as it is and nothing is deleted. The checks run in the
"deadfootage" helper that the installer puts in the Dead Footage Tools folder
(Mac: ~/Library/Application Support, Windows: %APPDATA%), and the thresholds live in
settings.txt next to it.
--]]

local WINDOWS = package.config:sub(1, 1) == "\\"
local SEP = WINDOWS and "\\" or "/"
local TOOL_DIR = WINDOWS and (os.getenv("APPDATA") .. "\\Dead Footage Tools")
    or (os.getenv("HOME") .. "/Library/Application Support/Dead Footage Tools")
local ANALYZER = TOOL_DIR .. SEP .. (WINDOWS and "deadfootage.exe" or "deadfootage")
local JOB = TOOL_DIR .. SEP .. "job.tsv"
local RESULT = TOOL_DIR .. SEP .. "result.tsv"
local MESSAGE = TOOL_DIR .. SEP .. "message.txt"
local ANSWER = TOOL_DIR .. SEP .. "answer.txt" -- Windows: the Yes / No / Cancel answer
local CHOICE = TOOL_DIR .. SEP .. "cutbad-choice.txt" -- the last "Expect long clips" answer
local LOG = TOOL_DIR .. SEP .. "last-run.log"
local MIN_PIECE_SECONDS = 0.5 -- good bits shorter than this (after trimming to the timeline) go to review too
local KEEP = "Green"           -- clip / marker colour that means "never cut this"
local CLIP_MARKERS_FROM_IN_POINT = true -- timeline clip markers count frames from the clip's in point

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
    if WINDOWS then return '"' .. s .. '"' end -- Windows paths can't contain quotes
    return "'" .. s:gsub("'", "'\\''") .. "'"
end

-- Runs the helper and waits for it, returning what it printed (Mac). On Windows "start /wait"
-- gives it its own window (the progress console) and keeps cmd's quote handling out of the way;
-- answers come back through a file there.
local function run_helper(args)
    local output = {}
    if WINDOWS then
        os.execute('start "" /wait ' .. shell_quote(ANALYZER) .. " " .. args)
    else
        local pipe = io.popen(shell_quote(ANALYZER) .. " " .. args .. " 2>&1")
        for line in pipe:lines() do
            print(line)
            table.insert(output, line)
        end
        pipe:close()
    end
    return output
end

local function alert(title, message)
    if WINDOWS then
        -- Line breaks can't go through the Windows command line, so the summary goes via a file.
        local f = io.open(MESSAGE, "w")
        f:write(message)
        f:close()
        run_helper("alert " .. shell_quote(MESSAGE))
    else
        run_helper("alert " .. shell_quote(title) .. " " .. shell_quote(message))
    end
end

local function write_file(path, text)
    local f = io.open(path, "w")
    if f then
        f:write(text)
        f:close()
    end
end

local function read_line(path)
    local f = io.open(path, "r")
    if not f then return nil end
    local line = f:read("*l")
    f:close()
    return line
end

-- Asks whether to expect long clips, starting from last time's answer. Returns true or false,
-- or nil if cancelled.
local function ask_expect_long(timeline_name)
    local last = read_line(CHOICE) == "1"
    local expect_long
    if WINDOWS then
        -- The Windows helper can't see people or hear talking, so the question is plainer there.
        write_file(MESSAGE, "Checking \"" .. timeline_name .. "\" for bad footage.\n\n"
            .. "Expect long clips (interviews, tripod shots)?\n\n"
            .. "Yes: keep still shots however long they run.\n"
            .. "No: cut shots that hold still for 2 minutes or more.\n\n"
            .. "Either way, a still shot of nothing (floor, wall) is cut, and anything marked green "
            .. "(a green clip, or a green marker on a moment) is never cut.")
        os.remove(ANSWER)
        run_helper("ask " .. shell_quote(MESSAGE) .. " " .. shell_quote(ANSWER) .. (last and " --yes" or ""))
        local answer = read_line(ANSWER)
        if answer ~= "yes" and answer ~= "no" then return nil end
        expect_long = answer == "yes"
    else
        for _, line in ipairs(run_helper("form " .. shell_quote("Cut Bad Footage") .. " "
            .. shell_quote("Checking \"" .. timeline_name .. "\" for bad footage.\n\n"
                .. "Long still shots with someone in them or talking (interviews, tripod portraits) "
                .. "are always kept. A still shot of nothing (floor, wall) is always cut.\n\n"
                .. "Anything marked green (a green clip, or a green marker on a moment) is never cut.") .. " "
            .. shell_quote((last and "*" or "") .. "check:Expect long clips: keep long still shots "
                .. "with nobody in them too (scenery, products)"))) do
            local ticked = line:match("^check:([01])$")
            if ticked then expect_long = ticked == "1" end
        end
        if expect_long == nil then return nil end
    end
    write_file(CHOICE, expect_long and "1\n" or "0\n")
    return expect_long
end

-- Green markers as { frame, length in frames } (Resolve's marker lists are keyed by frame).
local function green_marks(markers)
    local list = {}
    for frame, m in pairs(markers or {}) do
        if type(m) == "table" and m.color == KEEP then
            table.insert(list, { tonumber(frame), math.max(1, tonumber(m.duration) or 1) })
        end
    end
    return list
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

-- Resolve's lists can carry an extra count entry, so only the numbered entries are read.
local function track_items(timeline, track)
    local list = {}
    for _, item in ipairs(timeline:GetItemListInTrack("video", track) or {}) do table.insert(list, item) end
    return list
end

local function timeline_items(timeline)
    local list = track_items(timeline, 1)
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

-- Scripts run from Resolve's menu are handed a ready-made `resolve`; Resolve() is the fallback.
local function get_resolve()
    if resolve then return resolve end
    local ok, app = pcall(function() return Resolve() end)
    if ok and app then return app end
    if bmd and bmd.scriptapp then return bmd.scriptapp("Resolve") end
end

local function main()
    if not file_exists(ANALYZER) then
        print("Cut Bad Footage isn't installed yet: run its installer, then try again.")
        return
    end
    local app = get_resolve()
    if not app then
        alert("Cut Bad Footage", "Couldn't connect to Resolve. Run this from Workspace > Scripts inside Resolve.")
        return
    end
    local project = app:GetProjectManager():GetCurrentProject()
    local timeline = project and project:GetCurrentTimeline()
    if not timeline then
        alert("Cut Bad Footage", "Open the timeline you want checked, then run this again.")
        return
    end
    local media_pool = project:GetMediaPool()
    local timeline_name = timeline:GetName()
    log("Timeline: %s", timeline_name)

    -- Gather the clips on V1, one analysis per source file.
    local timeline_fps = tonumber(timeline:GetSetting("timelineFrameRate"))
    local timeline_start = timeline:GetStartFrame()
    local ruler_marks = green_marks(timeline:GetMarkers())
    local clips, not_media, paths, ids = {}, {}, {}, {}
    for _, item in ipairs(timeline_items(timeline)) do
        local mpi = item:GetMediaPoolItem()
        local path = mpi and mpi:GetClipProperty("File Path") or ""
        if path ~= "" then
            if not ids[path] then
                table.insert(paths, path)
                ids[path] = #paths
            end
            local clip = {
                mpi = mpi, path = path, id = ids[path], name = item:GetName(),
                fps = tonumber(mpi:GetClipProperty("FPS")),
                first = item:GetSourceStartFrame(), last = item:GetSourceEndFrame(),
            }
            -- Source range in frames from the start of the file, end exclusive. GetSourceStartFrame and
            -- GetSourceEndFrame each read a frame off depending on how the clip got onto the timeline,
            -- so the start comes from how far the clip could be extended to the left (its frames before
            -- the in point) and the end from its length on the timeline.
            local ratio = (clip.fps and timeline_fps) and clip.fps / timeline_fps or 1
            local left = item:GetLeftOffset(true)
            if left then
                clip.first = math.floor(left * ratio + 0.5)
                clip.last = clip.first + math.floor(item:GetDuration() * ratio + 0.5)
            end
            local frames = tonumber(mpi:GetClipProperty("Frames"))
            clip.first = math.max(0, clip.first)
            if frames then clip.last = math.min(clip.last, frames) end
            -- Green means "never cut": a green clip stays whole, and a green marker keeps whatever
            -- would have been cut around it. Marked frames as source frame ranges, end exclusive.
            clip.keep = item:GetClipColor() == KEEP
            clip.protect = {}
            local function protect(from, length) table.insert(clip.protect, { from, from + length }) end
            local function scaled(frames) return math.max(1, math.floor(frames * ratio + 0.5)) end
            local offset = item:GetStart() - timeline_start
            for _, m in ipairs(ruler_marks) do
                if m[1] < offset + item:GetDuration() and m[1] + m[2] > offset then
                    protect(clip.first + math.floor((m[1] - offset) * ratio + 0.5), scaled(m[2]))
                end
            end
            for _, m in ipairs(green_marks(item:GetMarkers())) do
                protect((CLIP_MARKERS_FROM_IN_POINT and clip.first or 0) + math.floor(m[1] * ratio + 0.5), scaled(m[2]))
            end
            for _, m in ipairs(green_marks(mpi:GetMarkers())) do protect(m[1], m[2]) end
            if clip.keep or #clip.protect > 0 then
                log("  %s is marked green: %s", clip.name, clip.keep and "the whole clip" or (#clip.protect .. " marker(s)"))
            end
            log("  %s  source %d-%d (Resolve start %s, end %s, left offset %s)  timeline length %d  clip fps %s, timeline fps %s",
                clip.name, clip.first, clip.last, tostring(item:GetSourceStartFrame()), tostring(item:GetSourceEndFrame()),
                tostring(left), item:GetDuration(), tostring(clip.fps), tostring(timeline_fps))
            table.insert(clips, clip)
        else
            table.insert(not_media, item:GetName())
        end
    end
    if #clips == 0 then
        alert("Cut Bad Footage", "There are no video clips on track V1 of \"" .. timeline_name .. "\".")
        return
    end

    local expect_long = ask_expect_long(timeline_name)
    if expect_long == nil then
        log("Cancelled; nothing was changed.")
        save_log()
        return
    end
    log("Expect long clips: %s", expect_long and "yes" or "no")

    -- Run the checks. The helper shows its own progress window (Mac: with a Cancel button;
    -- Windows: a console window, and closing it cancels).
    os.remove(RESULT)
    local job = io.open(JOB, "w")
    for id, path in ipairs(paths) do job:write(id, "\t", path, "\n") end
    job:close()
    run_helper("analyze " .. shell_quote(JOB) .. " " .. shell_quote(RESULT) .. (WINDOWS and "" or " --ui")
        .. (expect_long and " --long" or ""))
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
            results[id] = { fps = tonumber(f[4]), bad = {}, kept = {} }
        elseif f[2] == "BAD" then
            table.insert(results[id].bad, { start = tonumber(f[3]), stop = tonumber(f[4]), reason = f[5] })
        elseif f[2] == "KEPT" then
            -- A long still stretch that was kept on purpose (someone in shot, talking, or long clips expected).
            table.insert(results[id].kept, { start = tonumber(f[3]), stop = tonumber(f[4]), reason = f[5] })
        elseif f[2] == "ERROR" then
            results[id] = { error = f[3] }
        end
    end

    -- Split each clip's range into good pieces and cut pieces (source frames, end exclusive).
    local good, cut, failed = {}, {}, {}
    local saved = {} -- stretches that would have been cut but were marked green
    local kept = {} -- long still stretches kept on purpose, by reason: list of clip names
    local cuts_waiting = {} -- cuts since the last good piece, noted on the next one in the Good timeline
    local function add_cut(clip, from, to, reason)
        local piece = { clip = clip, from = from, to = to, reason = reason }
        table.insert(cut, piece)
        table.insert(cuts_waiting, piece)
    end
    for _, clip in ipairs(clips) do
        local r = results[clip.id] or { error = "not checked" }
        if r.error then
            table.insert(failed, clip.name .. " (" .. r.error .. ")")
            table.insert(good, { clip = clip, from = clip.first, to = clip.last, cuts_before = cuts_waiting })
            cuts_waiting = {}
        else
            local fps = clip.fps or r.fps
            for _, k in ipairs(r.kept) do
                local from = math.max(clip.first, math.floor(k.start * fps + 0.5))
                local to = math.min(clip.last, math.floor(k.stop * fps + 0.5))
                if to > from then
                    kept[k.reason] = kept[k.reason] or {}
                    table.insert(kept[k.reason], clip.name)
                    log("  kept %s %s-%s: %s", clip.name, seconds_text(from / fps), seconds_text(to / fps), k.reason)
                end
            end
            local min_piece = math.floor(MIN_PIECE_SECONDS * fps + 0.5)
            -- Bad stretches touching anything marked green stay in.
            local cuts = {}
            for _, b in ipairs(r.bad) do
                local from = math.max(clip.first, math.floor(b.start * fps + 0.5))
                local to = math.min(clip.last, math.floor(b.stop * fps + 0.5))
                local marked = clip.keep
                for _, p in ipairs(clip.protect) do marked = marked or (p[1] < to and p[2] > from) end
                if marked and to > from then
                    table.insert(saved, { clip = clip, from = from, to = to, reason = b.reason })
                    log("  kept %s %s-%s, marked green: %s", clip.name, seconds_text(from / fps), seconds_text(to / fps), b.reason)
                elseif not marked then
                    table.insert(cuts, b)
                end
            end
            local pieces, pos = {}, clip.first
            for _, b in ipairs(cuts) do
                local from = math.max(pos, math.floor(b.start * fps + 0.5))
                local to = math.min(clip.last, math.floor(b.stop * fps + 0.5))
                if to > from then
                    if from > pos then table.insert(pieces, { from = pos, to = from }) end
                    table.insert(pieces, { from = from, to = to, reason = b.reason })
                    pos = to
                end
            end
            if clip.last > pos then table.insert(pieces, { from = pos, to = clip.last }) end
            for _, p in ipairs(pieces) do
                if p.reason then
                    add_cut(clip, p.from, p.to, p.reason)
                elseif #pieces > 1 and p.to - p.from < min_piece then
                    add_cut(clip, p.from, p.to, "leftover too short to use")
                else
                    table.insert(good, { clip = clip, from = p.from, to = p.to, cuts_before = cuts_waiting })
                    cuts_waiting = {}
                end
            end
        end
    end

    local function seconds_of(pieces)
        local total = 0
        for _, p in ipairs(pieces) do total = total + (p.to - p.from) / (p.clip.fps or 24) end
        return total
    end
    log("Good pieces: %d (%s)   Cut pieces: %d (%s)", #good, seconds_text(seconds_of(good)), #cut, seconds_text(seconds_of(cut)))

    -- e.g. "Kept 3 long still shots: 2 with someone in shot (A007, A012 x2), 1 with someone talking (A020)."
    local kept_text, kept_parts, kept_count = "", {}, 0
    for _, reason in ipairs({ "someone in shot", "someone talking", "long clips expected" }) do
        local names = kept[reason]
        if names then
            kept_count = kept_count + #names
            local order, times = {}, {}
            for _, n in ipairs(names) do
                if not times[n] then table.insert(order, n) end
                times[n] = (times[n] or 0) + 1
            end
            local shown = {}
            for i = 1, math.min(#order, 4) do
                shown[i] = order[i] .. (times[order[i]] > 1 and " x" .. times[order[i]] or "")
            end
            local list = table.concat(shown, ", ") .. (#order > 4 and string.format(" and %d more", #order - 4) or "")
            local why = reason == "long clips expected" and "because you expect long clips" or ("with " .. reason)
            table.insert(kept_parts, { count = #names, why = why, list = list })
        end
    end
    if #kept_parts == 1 then
        local p = kept_parts[1]
        kept_text = string.format("\nKept %d long still shot%s %s (%s).", p.count, p.count == 1 and "" or "s", p.why, p.list)
    elseif #kept_parts > 1 then
        local texts = {}
        for _, p in ipairs(kept_parts) do table.insert(texts, string.format("%d %s (%s)", p.count, p.why, p.list)) end
        kept_text = string.format("\nKept %d long still shots: %s.", kept_count, table.concat(texts, ", "))
    end

    if #saved > 0 then
        kept_text = kept_text .. string.format("\nKept %s you marked green that would have been cut (%d piece%s).",
            seconds_text(seconds_of(saved)), #saved, #saved == 1 and "" or "s")
    end

    local notes = {}
    if #failed > 0 then table.insert(notes, "Couldn't check (kept as they were): " .. table.concat(failed, ", ")) end
    if #not_media > 0 then table.insert(notes, "Left out (not video files): " .. table.concat(not_media, ", ")) end
    for track = 2, timeline:GetTrackCount("video") do
        if #track_items(timeline, track) > 0 then
            table.insert(notes, "Only track V1 was checked; clips on higher tracks aren't in the new timelines.")
            break
        end
    end
    local function finish(message)
        if #notes > 0 then message = message .. "\n\n" .. table.concat(notes, "\n") end
        log("%s", message)
        save_log()
        alert("Cut Bad Footage", message)
    end
    if #cut == 0 then
        finish("Nothing to cut in \"" .. timeline_name .. "\", so no new timelines were made." .. kept_text)
        return
    end

    -- Build a timeline from pieces; returns it with its V1 items in order.
    local mismatches = 0
    local function build(name, pieces)
        local tl = media_pool:CreateEmptyTimeline(unique_timeline_name(project, name))
        project:SetCurrentTimeline(tl)
        if #pieces > 0 then
            local infos = {}
            for _, p in ipairs(pieces) do
                -- endFrame is exclusive (the piece stops just before it).
                table.insert(infos, { mediaPoolItem = p.clip.mpi, startFrame = p.from, endFrame = p.to })
            end
            media_pool:AppendToTimeline(infos)
        end
        local placed = timeline_items(tl)
        if #placed ~= #pieces then
            log("Warning: %s has %d clips, expected %d", tl:GetName(), #placed, #pieces)
            mismatches = mismatches + 1
        end
        log("%s:", tl:GetName())
        for i, item in ipairs(placed) do
            local p = pieces[i]
            local ratio = (p and p.clip.fps and timeline_fps) and p.clip.fps / timeline_fps or 1
            local from = math.floor((item:GetLeftOffset(true) or 0) * ratio + 0.5)
            local length = math.floor(item:GetDuration() * ratio + 0.5)
            -- A frame either way is rounding; more means Resolve placed something other than asked.
            local ok = p and math.abs(from - p.from) <= 1 and math.abs(length - (p.to - p.from)) <= 1
            if not ok then mismatches = mismatches + 1 end
            log("    %s  source %s +%d%s", item:GetName(), tostring(from), length,
                ok and "" or string.format("  MISMATCH, expected %s +%s", p and p.from or "?", p and (p.to - p.from) or "?"))
        end
        return tl, placed
    end
    local function describe(p)
        local fps = p.clip.fps or 24
        return string.format("%s %s-%s: %s", p.clip.name, seconds_text(p.from / fps), seconds_text(p.to / fps), p.reason)
    end

    local good_tl, good_items = build(timeline_name .. " - Bad Cuts - Good", good)
    local good_start = good_tl:GetStartFrame()
    for i, item in ipairs(good_items) do
        local waiting = good[i] and good[i].cuts_before or {}
        if #waiting > 0 then
            local lines = {}
            for _, p in ipairs(waiting) do table.insert(lines, describe(p)) end
            good_tl:AddMarker(item:GetStart() - good_start, "Red", "Cut " .. seconds_text(seconds_of(waiting)),
                table.concat(lines, "\n"), 1)
        end
    end
    if #cuts_waiting > 0 and #good_items > 0 then
        local lines = {}
        for _, p in ipairs(cuts_waiting) do table.insert(lines, describe(p)) end
        good_tl:AddMarker(good_items[#good_items]:GetEnd() - good_start - 1, "Red",
            "Cut " .. seconds_text(seconds_of(cuts_waiting)), table.concat(lines, "\n"), 1)
    end

    local cut_tl, cut_items = build(timeline_name .. " - Bad Cuts - Removed (Review)", cut)
    local cut_start = cut_tl:GetStartFrame()
    for i, item in ipairs(cut_items) do
        local p = cut[i]
        if p then cut_tl:AddMarker(item:GetStart() - cut_start, "Red", p.reason, describe(p), item:GetDuration()) end
    end
    for _, tl in ipairs({ good_tl, cut_tl }) do
        local count = 0
        for _, marker in pairs(tl:GetMarkers() or {}) do
            if type(marker) == "table" then count = count + 1 end
        end
        log("%s: %d markers", tl:GetName(), count)
    end
    if mismatches > 0 then
        table.insert(notes, string.format(
            "Warning: %d pieces didn't land where expected. Check before trusting these timelines; details are in last-run.log.",
            mismatches))
    end

    finish(string.format(
        "Checked %d clips from \"%s\".\n\nKept %s in \"%s\".%s\nCut %s in %d piece%s into \"%s\" (now open), each marked with why.\n\nYour original timeline wasn't changed.",
        #clips, timeline_name, seconds_text(seconds_of(good)), good_tl:GetName(), kept_text,
        seconds_text(seconds_of(cut)), #cut, #cut == 1 and "" or "s", cut_tl:GetName()))
end

main()
