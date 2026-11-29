-- Cull Assist: the popup when a check is done. Arguments: title, message, button, file.
-- With a button name, a second button opens the file (the contact sheet or the log).
-- Shown in Capture One when it's open. It closes by itself after an hour.

on run argv
	set theTitle to item 1 of argv
	set theMessage to item 2 of argv
	set openButton to item 3 of argv
	set theFile to item 4 of argv
	if openButton is "" then
		set theButtons to {"OK"}
	else
		set theButtons to {openButton, "OK"}
	end if
	with timeout of 7200 seconds
		if application "Capture One" is running then
			tell application "Capture One" to set answer to display alert theTitle message theMessage buttons theButtons default button "OK" giving up after 3600
		else
			activate
			set answer to display alert theTitle message theMessage buttons theButtons default button "OK" giving up after 3600
		end if
	end timeout
	if openButton is not "" and button returned of answer is openButton then
		do shell script "open " & quoted form of theFile
	end if
end run
