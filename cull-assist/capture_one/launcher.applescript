-- Cull Assist, for Capture One's Scripts menu.
-- Checks the selected shots (with one or none selected: every shot in the open collection)
-- in the background, so Capture One stays usable.
-- Full check: when it's done, marks the shots by your rating guide (1 star on usable shots with
-- no stars yet; orange = maybe, purple = misfire, blue = near-duplicate; never red or yellow)
-- and shows a notification with the counts.
-- Sample: checks 100 shots and opens the contact sheet, for tuning the settings.
-- It only reads your photos. It never moves, renames or deletes them.
-- install.sh builds "Cull Assist.scpt" and "Cull Assist – Sample.scpt" from this file.

property sampleMode : «SAMPLE_MODE»

-- The work happens in a handler: AppleScript saves a run handler's variables back into the
-- script file, which would store every run's file list inside this script.
on run
	startCheck()
end run

on startCheck()
	set supportDir to (POSIX path of (path to application support folder from user domain)) & "Cull Assist/"
	set cacheDir to (POSIX path of (path to library folder from user domain)) & "Caches/Cull Assist/"
	set logFile to (POSIX path of (path to library folder from user domain)) & "Logs/Cull Assist.log"
	try
		tell application "Capture One"
			set theDoc to current document
			set theCollection to current collection of theDoc
			set collectionID to id of theCollection
			set collectionName to name of theCollection
			set docName to name of theDoc
			set chosen to path of parent image of (every variant of theDoc whose selected is true)
			if (count of chosen) < 2 then
				set chosen to path of parent image of every variant of theDoc
				set scopeWords to ((count of chosen) as text) & " shots in " & collectionName
			else
				set scopeWords to ((count of chosen) as text) & " selected shots"
			end if
		end tell
	on error errText
		display alert "Cull Assist" message "Open a session or catalog in Capture One first." & return & return & errText
		return
	end try
	if (count of chosen) is 0 then
		display alert "Cull Assist" message "There are no shots in " & collectionName & "."
		return
	end if

	-- The report is named after the session and the collection.
	set AppleScript's text item delimiters to {".cosessiondb", ".cocatalogdb", ".cocatalog"}
	set nameParts to text items of docName
	set AppleScript's text item delimiters to ""
	set runName to (nameParts as text) & " " & collectionName

	-- Hand the file paths over in a text file, one per line.
	do shell script "mkdir -p " & quoted form of cacheDir & " " & quoted form of (do shell script "dirname " & quoted form of logFile)
	if sampleMode then
		set listFile to cacheDir & "selection-sample.txt"
	else
		set listFile to cacheDir & "selection.txt"
	end if
	set AppleScript's text item delimiters to linefeed
	set listText to (chosen as text) & linefeed
	set AppleScript's text item delimiters to ""
	set f to open for access (POSIX file listFile) with write permission
	try
		set eof f to 0
		write listText to f as «class utf8»
	end try
	close access f

	if sampleMode then
		set modeArgs to " --sample"
	else
		set modeArgs to " --apply-tags"
	end if
	set command to "nohup " & quoted form of (supportDir & "venv/bin/python") & " " & ¬
		quoted form of (supportDir & "app/cull_assist.py") & " --files-from " & quoted form of listFile & ¬
		" --name " & quoted form of runName & " --collection-id " & quoted form of collectionID & ¬
		" --notify" & modeArgs & " >> " & quoted form of logFile & " 2>&1 < /dev/null &"
	do shell script command

	-- A short popup rather than a notification: notifications can be switched off or hidden by a
	-- Focus. It closes by itself; the check is already running in the background.
	if sampleMode then
		set startWords to "Checking a sample of " & scopeWords & ". The contact sheet opens when it's ready."
	else
		set startWords to "Checking " & scopeWords & ". Keep working; another popup appears when it's done."
	end if
	tell application "Capture One" to display alert "Cull Assist is running" message startWords buttons {"OK"} default button "OK" giving up after 5
end startCheck
