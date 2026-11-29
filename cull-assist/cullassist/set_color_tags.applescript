-- Cull Assist: sets Capture One colour tags and keywords by file name.
-- Red = REJECT, yellow = REVIEW, green = the only KEEP in its burst.
-- Keywords: Cull Assist > Eyes closed, and Cull Assist > Burst NN on every shot in a burst.
-- Nothing else is changed. It looks in the collection the check was started from (or, if that
-- can't be found, the collection that's open now).
-- A colour tag you set yourself is kept. Tags Cull Assist set on an earlier run are updated or
-- cleared. Only keywords under Cull Assist are added or removed; your own keywords are never touched.
-- To run it by hand: open it in Script Editor with the session open in Capture One, and press Run.

property collectionID : «COLLECTION_ID»
property redNames : «RED_NAMES»
property yellowNames : «YELLOW_NAMES»
property greenNames : «GREEN_NAMES»
-- Tags Cull Assist set on an earlier run:
property oldRed : «OLD_RED»
property oldYellow : «OLD_YELLOW»
property oldGreen : «OLD_GREEN»
-- Keywords each shot should have: a line per shot, file name, tab, keywords split by "|".
property keywordParent : «KEYWORD_PARENT»
property wantedKeywordText : «WANTED_KEYWORDS»

on wantedTag(n)
	if redNames contains n then return 1
	if yellowNames contains n then return 3
	if greenNames contains n then return 4
	return 0
end wantedTag

on earlierTag(n)
	if oldRed contains n then return 1
	if oldYellow contains n then return 3
	if oldGreen contains n then return 4
	return 0
end earlierTag

on wantedKeywords(n)
	set lookFor to linefeed & n & tab
	set found to offset of lookFor in wantedKeywordText
	if found is 0 then return {}
	set startAt to found + (length of lookFor)
	set endAt to startAt + 300
	if endAt > (length of wantedKeywordText) then set endAt to length of wantedKeywordText
	set lineText to paragraph 1 of (text startAt thru endAt of wantedKeywordText)
	set AppleScript's text item delimiters to "|"
	set kwList to text items of lineText
	set AppleScript's text item delimiters to ""
	return kwList
end wantedKeywords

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
		set keywordIDs to id of keywords of every variant of theCollection
	end tell

	set changeLines to {}
	set matched to 0
	set setCount to 0
	set clearedCount to 0
	set leftCount to 0
	set addedCount to 0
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
			if nowTag is 0 or nowTag is had then
				if nowTag is not want then
					tell application "Capture One" to set color tag of variant id vid of theCollection to want
					set setCount to setCount + 1
					set end of changeLines to "SET" & tab & n & tab & want
				end if
			else if nowTag is not want then
				-- a colour tag you set yourself: leave it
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

		-- Keywords: only the ones under Cull Assist.
		set haveIDs to item i of keywordIDs
		set wantNames to my wantedKeywords(n)
		repeat with kid in haveIDs
			set kid to kid as text
			if kid starts with ownPrefix then
				set kwName to text ((length of ownPrefix) + 1) thru -1 of kid
				if wantNames does not contain kwName then
					tell application "Capture One" to delete (every keyword of variant id vid of theCollection whose id is kid)
					set removedCount to removedCount + 1
				end if
			end if
		end repeat
		repeat with kwName in wantNames
			set kwName to kwName as text
			if haveIDs does not contain (ownPrefix & kwName) then
				tell application "Capture One" to tell variant id vid of theCollection to make new keyword with properties {name:kwName, parent:keywordParent}
				set addedCount to addedCount + 1
			end if
		end repeat
		if (count of wantNames) is 0 and haveIDs contains keywordParent then
			tell application "Capture One" to delete (every keyword of variant id vid of theCollection whose id is keywordParent)
		end if
	end repeat

	set AppleScript's text item delimiters to linefeed
	set summaryLine to "SUMMARY" & tab & matched & tab & setCount & tab & clearedCount & tab & leftCount & tab & addedCount & tab & removedCount
	set outText to ({summaryLine} & changeLines) as text
	set AppleScript's text item delimiters to ""
	return outText
end run
