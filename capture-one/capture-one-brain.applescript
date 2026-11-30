-- Capture One, as you work: notes for Mother.
-- It runs on its own every few minutes while Capture One is open (capture_one_auto.py, put in place by install.sh),
-- and from Capture One's Scripts menu whenever you like.
-- It READS the current collection and changes nothing: ratings, colour tags and picks for every frame, and the
-- adjustments and styles of the frames you have selected. capture_one_brain.py works out what changed and drops
-- one file in Mother's inbox. No pop-ups; if Mother is not installed, nothing happens.

property mostSelected : 200 -- adjustments are read for at most this many selected frames, to stay quick

on joinList(theList, sep)
	set {oldDelims, AppleScript's text item delimiters} to {AppleScript's text item delimiters, sep}
	set out to theList as text
	set AppleScript's text item delimiters to oldDelims
	return out
end joinList

on clean(value)
	-- one plain cell: no tabs or line breaks
	try
		set t to value as text
	on error
		return ""
	end try
	set {oldDelims, AppleScript's text item delimiters} to {AppleScript's text item delimiters, {tab, return, linefeed}}
	set parts to text items of t
	set AppleScript's text item delimiters to " "
	set t to parts as text
	set AppleScript's text item delimiters to oldDelims
	return t
end clean

on adjustmentCells(v)
	-- In capture_one_brain.py FIELDS order. A value Capture One will not give stays empty.
	set cells to {}
	tell application "Capture One"
		try
			set a to adjustments of v
		on error
			return {}
		end try
		try
			set end of cells to my clean(exposure of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(contrast of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(brightness of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(saturation of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(highlight recovery of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(shadow recovery of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(white recovery of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(black recovery of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(temperature of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(tint of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(clarity amount of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(clarity structure of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(dehaze amount of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(vignetting amount of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(film grain impact of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(film curve of a)
		on error
			set end of cells to ""
		end try
		try
			set end of cells to my clean(color profile of a)
		on error
			set end of cells to ""
		end try
	end tell
	return cells
end adjustmentCells

on run
	if application "Capture One" is not running then return -- never opens it
	set helper to POSIX path of (path to application support folder from user domain) & "shakusky-skills/capture-one/capture_one_brain.py"
	tell application "Capture One"
		try
			set collName to (name of current document) & " / " & (name of current collection of current document)
		on error
			return -- no catalog or session open
		end try
		-- One Apple event each, for every frame in the collection.
		set vIds to id of every variant
		set vNames to name of every variant
		set vRatings to rating of every variant
		set vTags to color tag of every variant
		set vPicks to pick of every variant
		set picked to {}
		try
			set picked to (every variant whose selected is true)
		end try
	end tell

	set selectedIds to {}
	set selectedCells to {}
	set n to 0
	repeat with v in picked
		set n to n + 1
		if n > mostSelected then exit repeat
		tell application "Capture One"
			set vid to id of v
			set vStyles to {}
			try
				set vStyles to styles of v
			end try
		end tell
		set end of selectedIds to (vid as text)
		set end of selectedCells to {my joinList(vStyles, ", ")} & my adjustmentCells(v)
	end repeat

	set rows to {}
	repeat with i from 1 to count of vIds
		set vid to (item i of vIds) as text
		set restCells to {""}
		repeat with j from 1 to count of selectedIds
			if item j of selectedIds is vid then
				set restCells to item j of selectedCells
				exit repeat
			end if
		end repeat
		set row to {my clean(vid), my clean(item i of vNames), my clean(item i of vRatings), my clean(item i of vTags), my clean(item i of vPicks)} & restCells
		set end of rows to my joinList(row, tab)
	end repeat

	set tsv to POSIX path of (path to temporary items from user domain) & "capture-one-brain.tsv"
	set f to open for access (POSIX file tsv) with write permission
	try
		set eof of f to 0
		write (my joinList(rows, linefeed)) to f as «class utf8»
	end try
	close access f
	try
		do shell script "/usr/bin/python3 " & quoted form of helper & " read " & quoted form of tsv & " " & quoted form of collName & "; rm -f " & quoted form of tsv
	end try
end run
