-- Cull Assist: marks shots in Capture One by Starky's rating guide, by file name.
-- 1 star on usable shots that have no stars yet (a star he set is never changed; never 2 to 5).
-- Orange = maybe, purple = misfire or closed eyes, blue = a near-duplicate in a burst.
-- Never red or yellow (his 5s): a red or yellow tag is never set, changed or cleared.
-- A colour tag you set yourself is kept. Colours Cull Assist set on an earlier run are updated or
-- cleared. No keywords: ones an older Cull Assist added under "Cull Assist" are taken off; yours never.
-- It looks in the collection the check was started from (or, if that can't be found, the open one).
-- To run it by hand: open it in Script Editor with the session open in Capture One, and press Run.

property collectionID : «COLLECTION_ID»
property starNames : «STAR_NAMES»
property orangeNames : «ORANGE_NAMES»
property blueNames : «BLUE_NAMES»
property purpleNames : «PURPLE_NAMES»
-- Colours Cull Assist set on an earlier run (green: from before the rating guide):
property oldOrange : «OLD_ORANGE»
property oldGreen : «OLD_GREEN»
property oldBlue : «OLD_BLUE»
property oldPurple : «OLD_PURPLE»
property keywordParent : «KEYWORD_PARENT»

on wantedTag(n)
	if purpleNames contains n then return 7
	if blueNames contains n then return 5
	if orangeNames contains n then return 2
	return 0
end wantedTag

on earlierTag(n)
	if oldPurple contains n then return 7
	if oldBlue contains n then return 5
	if oldOrange contains n then return 2
	if oldGreen contains n then return 4
	return 0
end earlierTag

on run
	tell application "Capture One"
		set theDoc to current document
		set theCollection to missing value
		if collectionID is not "" then
			try
				set theCollection to collection id collectionID of theDoc
			end try
		end if
		if theCollection is missing value then set theCollection to current collection of theDoc
		set variantIDs to id of every variant of theCollection
		set fileNames to name of parent image of every variant of theCollection
		set currentTags to color tag of every variant of theCollection
		set currentStars to rating of every variant of theCollection
		set keywordIDs to id of keywords of every variant of theCollection
	end tell

	set changeLines to {}
	set matched to 0
	set setCount to 0
	set clearedCount to 0
	set leftCount to 0
	set starCount to 0
	set removedCount to 0
	set ownPrefix to keywordParent & "|"
	repeat with i from 1 to count of variantIDs
		set n to item i of fileNames
		set vid to item i of variantIDs
		set nowTag to item i of currentTags
		set want to my wantedTag(n)
		set had to my earlierTag(n)
		if want > 0 then
			set matched to matched + 1
			if nowTag is 0 or (had > 0 and nowTag is had) then
				if nowTag is not want then
					tell application "Capture One" to set color tag of variant id vid of theCollection to want
					set setCount to setCount + 1
					set end of changeLines to "SET" & tab & n & tab & want
				end if
			else if nowTag is not want then
				-- a colour tag you set yourself (red and yellow always): leave it
				set leftCount to leftCount + 1
				set end of changeLines to "LEFT" & tab & n
			end if
		else if had > 0 then
			if nowTag is had then
				tell application "Capture One" to set color tag of variant id vid of theCollection to 0
				set clearedCount to clearedCount + 1
				set end of changeLines to "SET" & tab & n & tab & 0
			else
				set end of changeLines to "LEFT" & tab & n
			end if
		end if

		-- 1 star, only where there are no stars yet.
		if starNames contains n then
			set matched to matched + 1
			if (item i of currentStars) is 0 then
				tell application "Capture One" to set rating of variant id vid of theCollection to 1
				set starCount to starCount + 1
				set end of changeLines to "STAR" & tab & n
			end if
		end if

		-- Keywords an older Cull Assist added: only the ones under Cull Assist.
		set haveIDs to item i of keywordIDs
		repeat with kid in haveIDs
			set kid to kid as text
			if kid starts with ownPrefix or kid is keywordParent then
				tell application "Capture One" to delete (every keyword of variant id vid of theCollection whose id is kid)
				set removedCount to removedCount + 1
			end if
		end repeat
	end repeat

	set AppleScript's text item delimiters to linefeed
	set summaryLine to "SUMMARY" & tab & matched & tab & setCount & tab & clearedCount & tab & leftCount & tab & starCount & tab & removedCount
	set outText to ({summaryLine} & changeLines) as text
	set AppleScript's text item delimiters to ""
	return outText
end run
