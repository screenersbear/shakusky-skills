--[[
Make Vertical Timeline

Copies the current timeline as "<timeline> - Vertical", with every track and setting kept but
width and height swapped (1920x1080 becomes 1080x1920), with each video clip set to fill the
vertical frame and following its subject (the person, or with nobody in shot whatever stands
out most) with Position keyframes: the Inspector's own keyframes (Transform > Position), which
can be moved, added or deleted on the Edit page like any others. No Fusion.

Resolve's scripting can't add Inspector keyframes itself, so the copy is made by exporting the
timeline as FCPXML, adding the keyframes there (the helper) and importing it back. An import
leaves some things behind, so clip grades, clip colours, markers, disabled clips and track names
are copied over from the original afterwards. A timeline grade (Color page, Timeline nodes),
Fusion effects, titles and other Resolve-only effects don't come across; the summary lists them,
and says how to paste a timeline grade over by hand.

The original timeline is left as it is. Subjects are found by the "deadfootage" helper
(Apple's Vision, so this one is Mac only), installed with Cut Bad Footage.
--]]

local WINDOWS = package.config:sub(1, 1) == "\\"
local TOOL_DIR = (os.getenv("HOME") or "") .. "/Library/Application Support/Dead Footage Tools"
local ANALYZER = TOOL_DIR .. "/deadfootage"
local JOB = TOOL_DIR .. "/track-job.tsv"
local RESULT = TOOL_DIR .. "/track-result.tsv"
local LOG = TOOL_DIR .. "/vertical-last-run.log"
local EXPORTED = TOOL_DIR .. "/vertical-export.fcpxml" -- the timeline as Resolve exports it (a bundle folder)
local VERTICAL_XML = TOOL_DIR .. "/vertical-import.fcpxml" -- the same with Fill and the follow keyframes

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

-- Runs the helper and waits for it, returning what it printed.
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
    run_helper("alert " .. shell_quote("Make Vertical Timeline") .. " " .. shell_quote(message))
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

-- Every clip on every video track.
local function video_items(timeline)
    local list = {}
    for track = 1, timeline:GetTrackCount("video") do
        for _, item in ipairs(timeline:GetItemListInTrack("video", track) or {}) do table.insert(list, item) end
    end
    return list
end

local function main()
    if WINDOWS then
        print("Make Vertical Timeline is Mac only for now.")
        return
    end
    if not file_exists(ANALYZER) then
        print("Make Vertical Timeline isn't installed yet: run the installer, then try again.")
        return
    end
    local app = get_resolve()
    local project = app and app:GetProjectManager():GetCurrentProject()
    local timeline = project and project:GetCurrentTimeline()
    if not timeline then
        alert("Open the timeline you want a vertical copy of, then run this again.")
        return
    end
    local name = timeline:GetName()
    local width = tonumber(timeline:GetSetting("timelineResolutionWidth"))
    local height = tonumber(timeline:GetSetting("timelineResolutionHeight"))
    if not width or not height or width <= height then
        alert("\"" .. name .. "\" is already vertical (" .. tostring(width) .. "x" .. tostring(height) .. ").")
        return
    end
    local aspect = height / width -- the vertical frame's width / height
    log("Timeline: %s (%dx%d) -> %dx%d", name, width, height, height, width)

    -- Real video files are tracked, each source file once. Fusion effects can't go through FCPXML.
    local paths, ids, with_fusion = {}, {}, {}
    for _, item in ipairs(video_items(timeline)) do
        local mpi = item:GetMediaPoolItem()
        local path = mpi and mpi:GetClipProperty("File Path") or ""
        local codec = mpi and mpi:GetClipProperty("Video Codec") or ""
        if path ~= "" and codec ~= "" and not (mpi:GetClipProperty("Type") or ""):find("Still") and not ids[path] then
            table.insert(paths, path)
            ids[path] = #paths
        end
        if item:GetFusionCompCount() > 0 then table.insert(with_fusion, item:GetName()) end
    end
    if #paths == 0 then
        alert("There are no video clips to reframe in \"" .. name .. "\".")
        return
    end

    -- Find the subject in each clip (the helper shows its own progress window with a Cancel button).
    os.remove(RESULT)
    local job = io.open(JOB, "w")
    for id, path in ipairs(paths) do job:write(id, "\t", path, "\n") end
    job:close()
    run_helper("track " .. shell_quote(JOB) .. " " .. shell_quote(RESULT) .. " " .. string.format("%.6f", aspect) .. " --ui")
    if not file_exists(RESULT) then
        log("Stopped before finishing; nothing was changed.")
        save_log()
        return
    end
    -- Export the timeline, give every horizontal video clip Fill and the follow as Position
    -- keyframes (the helper), and import that as the vertical copy.
    os.execute("rm -rf " .. shell_quote(EXPORTED))
    os.remove(VERTICAL_XML)
    if not timeline:Export(EXPORTED, app.EXPORT_FCPXML_1_10, app.EXPORT_NONE) then
        alert("Resolve couldn't export \"" .. name .. "\" to make the vertical copy.")
        return
    end
    -- FCPXML 1.10 comes out as a bundle folder with Info.fcpxml inside.
    local exported = file_exists(EXPORTED .. "/Info.fcpxml") and EXPORTED .. "/Info.fcpxml" or EXPORTED
    local reframed, skipped = 0, {}
    for _, line in ipairs(run_helper("verticalxml " .. shell_quote(exported) .. " " .. shell_quote(VERTICAL_XML)
        .. " " .. height .. " " .. width)) do
        local f = split_tabs(line)
        if f[1] == "CLIP" then
            reframed = reframed + 1
            log("  %s: %s keyframes", f[2], f[3])
        elseif f[1] == "SKIP" then
            table.insert(skipped, f[2] .. " (" .. f[3] .. ")")
        end
    end
    if not file_exists(VERTICAL_XML) then
        alert("Couldn't make the vertical copy of \"" .. name .. "\" (see vertical-last-run.log).")
        return
    end
    -- The import links to the clips already in the media pool instead of importing them again.
    local folders = {}
    local function collect(folder)
        table.insert(folders, folder)
        for _, sub in ipairs(folder:GetSubFolderList() or {}) do collect(sub) end
    end
    collect(project:GetMediaPool():GetRootFolder())
    -- Importing a vertical timeline switches the project's own resolution to vertical too (and with
    -- it every timeline that follows the project settings), so every project setting is noted here
    -- and put back once the copy has its own.
    local project_settings = project:GetSetting() or {}
    local vertical = project:GetMediaPool():ImportTimelineFromFile(VERTICAL_XML, {
        timelineName = unique_timeline_name(project, name .. " - Vertical"),
        importSourceClips = false, sourceClipsFolders = folders,
    })
    if not vertical then
        alert("Resolve couldn't import the vertical copy of \"" .. name .. "\".")
        return
    end
    project:SetCurrentTimeline(vertical)
    vertical:SetSetting("useCustomSettings", "1")
    vertical:SetSetting("timelineResolutionWidth", tostring(height))
    vertical:SetSetting("timelineResolutionHeight", tostring(width))
    for key, value in pairs(project_settings) do
        local now = project:GetSetting(key)
        if type(value) == "string" and now ~= value then
            log("  the import changed the project's %s (%s to %s); put back: %s", key, value, tostring(now),
                tostring(project:SetSetting(key, value)))
        end
    end
    log("Made %s at %sx%s; the project is %sx%s, \"%s\" %sx%s", vertical:GetName(),
        tostring(vertical:GetSetting("timelineResolutionWidth")), tostring(vertical:GetSetting("timelineResolutionHeight")),
        tostring(project:GetSetting("timelineResolutionWidth")), tostring(project:GetSetting("timelineResolutionHeight")),
        name, tostring(timeline:GetSetting("timelineResolutionWidth")), tostring(timeline:GetSetting("timelineResolutionHeight")))

    -- What an import leaves behind, copied from the original: grades, clip colours, markers,
    -- disabled clips and track names. Clips are matched by track and position.
    local old_start, new_start = timeline:GetStartFrame(), vertical:GetStartFrame()
    local colours, markers, missing = 0, 0, {}
    for frame, m in pairs(timeline:GetMarkers() or {}) do
        if type(m) == "table" and vertical:AddMarker(tonumber(frame), m.color, m.name, m.note, m.duration, m.customData or "") then
            markers = markers + 1
        end
    end
    for _, kind in ipairs({ "video", "audio" }) do
        for track = 1, timeline:GetTrackCount(kind) do
            local exists = track <= vertical:GetTrackCount(kind)
            if exists then vertical:SetTrackName(kind, track, timeline:GetTrackName(kind, track) or "") end
            local by_start = {}
            for _, it in ipairs(exists and vertical:GetItemListInTrack(kind, track) or {}) do
                by_start[it:GetStart() - new_start] = it
            end
            for _, old in ipairs(timeline:GetItemListInTrack(kind, track) or {}) do
                local new = by_start[old:GetStart() - old_start]
                if not new then
                    if kind == "video" then table.insert(missing, string.format("%s (V%d)", old:GetName(), track)) end
                else
                    local colour = old:GetClipColor() or ""
                    if colour ~= "" and new:SetClipColor(colour) then colours = colours + 1 end
                    for frame, m in pairs(old:GetMarkers() or {}) do
                        if type(m) == "table" and new:AddMarker(tonumber(frame), m.color, m.name, m.note, m.duration, m.customData or "") then
                            markers = markers + 1
                        end
                    end
                    if old:GetClipEnabled() == false then new:SetClipEnabled(false) end
                    if kind == "video" and not old:CopyGrades({ new }) then log("  couldn't copy the grade of %s", old:GetName()) end
                end
            end
        end
    end
    log("Copied %d clip colours and %d markers", colours, markers)

    -- The timeline's own grade (Color page, Timeline nodes) can't come across: a new timeline has no
    -- timeline nodes, a script can't add any, and saving stills as grade files fails from scripts. So
    -- the summary says what it is and how to paste it over.
    local timeline_grade = {}
    local graph = timeline:GetNodeGraph()
    for i = 1, graph and graph:GetNumNodes() or 0 do
        local lut = graph:GetLUT(i) or ""
        local tools = {}
        for _, tool in ipairs(graph:GetToolsInNode(i) or {}) do
            if not tool:match("^LUT") then table.insert(tools, tool) end
        end
        if lut ~= "" then table.insert(tools, 1, (lut:match("([^/]+)%.%w+$") or lut) .. " LUT") end
        table.insert(timeline_grade, #tools > 0 and table.concat(tools, " + ") or "an empty node")
    end
    if #timeline_grade > 0 then log("Timeline grade (not copied): %s", table.concat(timeline_grade, "; ")) end

    local message = string.format(
        "Made \"%s\" (%sx%s) with %d clips following the subject.\n\n"
            .. "The follow is Position keyframes on each clip (Inspector > Transform > Position): move, add or "
            .. "delete them like any keyframes. Clips are set to Fill, so the whole frame is there to reframe or zoom out.\n\n"
            .. "Copied over from the original: clip grades, clip colours, markers and track names.\n"
            .. "Your original timeline wasn't changed.",
        vertical:GetName(), tostring(height), tostring(width), reframed)
    if #timeline_grade > 0 then
        message = message .. "\n\nYour timeline grade (" .. table.concat(timeline_grade, "; ") .. ") can't be copied by a "
            .. "script. To copy it: on the Color page open the original, set the node editor to Timeline, select its "
            .. "node(s) and copy (Cmd+C); then open the vertical copy, set it to Timeline, and paste (Cmd+V)."
    end
    if #missing > 0 then message = message .. "\n\nDidn't come across (titles and effects can't): " .. table.concat(missing, ", ") end
    if #with_fusion > 0 then message = message .. "\n\nFusion effects weren't carried over on: " .. table.concat(with_fusion, ", ") end
    if #skipped > 0 then message = message .. "\n\nLeft as they were: " .. table.concat(skipped, ", ") end
    alert(message)
end

main()
