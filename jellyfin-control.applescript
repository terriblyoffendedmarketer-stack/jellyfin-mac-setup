-- Jellyfin Control - single app for all Jellyfin operations
-- Source of truth: ~/jellyfin-mac-setup/jellyfin-control.applescript. Installed app: ~/Documents/Jellyfin Control.app
-- Rebuild: osacompile -o "/tmp/jc.scpt" jellyfin-control.applescript, then copy it over
--   ~/Documents/Jellyfin Control.app/Contents/Resources/Scripts/main.scpt and copy the *.sh helpers into Contents/Resources/.

on run
	-- Detect current mode
	set currentMode to do shell script "JF=\"$HOME/Library/Application Support/jellyfin\"; if [ -L \"$JF/data\" ]; then echo 'Drive'; else echo 'Travel'; fi"
	
	set menuItems to {"Check TV Connection", "Show URL", "Scan Library", "Switch to Drive Mode", "Switch to Travel Mode", "Safe Eject Drive", "Stop Server", "Troubleshoot"}
	
	set menuChoice to choose from list menuItems with title "Jellyfin" with prompt "Current mode: " & currentMode & return & return & "Choose an action:" default items {"Check TV Connection"} OK button name "Go" cancel button name "Close"
	
	if menuChoice is false then return
	set menuChoice to item 1 of menuChoice
	
	if menuChoice is "Check TV Connection" then
		checkTV()
	else if menuChoice is "Show URL" then
		showURL()
	else if menuChoice is "Scan Library" then
		scanLibrary()
	else if menuChoice is "Switch to Drive Mode" then
		switchToDrive()
	else if menuChoice is "Switch to Travel Mode" then
		switchToTravel()
	else if menuChoice is "Safe Eject Drive" then
		safeEject()
	else if menuChoice is "Stop Server" then
		stopServer()
	else if menuChoice is "Troubleshoot" then
		troubleshoot()
	end if
end run

on safeEject()
	set hasDrive to do shell script "[ -d '/Volumes/Backup Plus' ] && echo 'yes' || echo 'no'"
	if hasDrive is "no" then
		display dialog "No hard drive detected to eject." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
		return
	end if
	
	set confirmEject to button returned of (display dialog "Safely eject the hard drive?" & return & return & "This will:" & return & "  • Stop Jellyfin server" & return & "  • Switch to travel mode" & return & "  • Kill any processes using the drive" & return & "  • Eject the drive" buttons {"Cancel", "Eject"} default button "Cancel" with title "Jellyfin" with icon caution)
	
	if confirmEject is "Eject" then
		set appRes to (POSIX path of (path to me)) & "Contents/Resources/"
		
		try
			set result to do shell script "bash " & quoted form of (appRes & "jellyfin-eject.sh") & " 2>&1"
		on error errMsg
			display dialog "Eject issue:" & return & return & errMsg buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
			return
		end try
		
		if result contains "ERROR:" then
			display dialog result buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
		else
			display dialog "Drive safely ejected." & return & return & "Jellyfin is now in travel mode with local content." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
		end if
	end if
end safeEject

on switchToDrive()
	set appRes to (POSIX path of (path to me)) & "Contents/Resources/"
	
	try
		set result to do shell script "bash " & quoted form of (appRes & "jellyfin-drive.sh") & " 2>&1"
	on error errMsg
		display dialog "Failed to switch to drive mode:" & return & return & errMsg buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
		return
	end try
	
	if result starts with "ERROR:" then
		set errDetail to text 8 thru -1 of result
		display dialog errDetail buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
	else if result starts with "ALREADY:" then
		display dialog "Already in drive mode. No changes needed." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	else
		display dialog "Switched to Drive Mode." & return & return & "Jellyfin is restarting with your hard drive library. The first scan may take a few minutes to index all movies." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	end if
end switchToDrive

on switchToTravel()
	set appRes to (POSIX path of (path to me)) & "Contents/Resources/"
	
	try
		set result to do shell script "bash " & quoted form of (appRes & "jellyfin-travel.sh") & " 2>&1"
	on error errMsg
		display dialog "Failed to switch to travel mode:" & return & return & errMsg buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
		return
	end try
	
	if result starts with "ERROR:" then
		set errDetail to text 8 thru -1 of result
		display dialog errDetail buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
	else if result starts with "ALREADY:" then
		display dialog "Already in travel mode. No changes needed." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	else
		display dialog "Switched to Travel Mode." & return & return & "Jellyfin is restarting with local content only (~/Movies, ~/TV). No hard drive needed." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	end if
end switchToTravel

on showURL()
	set theIP to do shell script "ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo ''"
	
	if theIP is "" then
		display dialog "Not connected to WiFi." buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
		return
	end if
	
	set theHostname to do shell script "hostname -s"
	set urlMsg to "Jellyfin is available at:" & return & return & "   " & theIP & ":8096" & return & "   " & theHostname & ".local:8096" & return & return & "Share either URL with anyone on the same WiFi."
	
	set urlAction to button returned of (display dialog urlMsg buttons {"Open in Browser", "Troubleshoot", "OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text))
	
	if urlAction is "Open in Browser" then
		open location "http://localhost:8096"
	else if urlAction is "Troubleshoot" then
		troubleshoot()
	end if
end showURL

on scanLibrary()
	set isRunning to do shell script "pgrep -f 'Jellyfin Server' > /dev/null 2>&1 && echo 'yes' || echo 'no'"
	
	if isRunning is "no" then
		display dialog "Jellyfin is not running. Start it first." buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
		return
	end if
	
	try
		do shell script "TOKEN=$(curl -s --max-time 10 -X POST http://localhost:8096/Users/AuthenticateByName -H 'Content-Type: application/json' -H 'X-Emby-Authorization: MediaBrowser Client=\"Control\", Device=\"Mac\", DeviceId=\"ctrl1\", Version=\"1.0\"' -d '{\"Username\": \"pjdruck\", \"Pw\": \"8544\"}' | python3 -c \"import sys,json; print(json.load(sys.stdin)['AccessToken'])\") && curl -s --max-time 10 -X POST 'http://localhost:8096/Library/Refresh' -H \"X-Emby-Token: $TOKEN\""
		display dialog "Library scan triggered — Jellyfin will pick up new films shortly." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	on error
		display dialog "Could not connect to Jellyfin. Is it running?" buttons {"OK"} default button "OK" with title "Jellyfin" with icon caution
	end try
end scanLibrary

on stopServer()
	set isRunning to do shell script "pgrep -f 'Jellyfin Server' > /dev/null 2>&1 && echo 'yes' || echo 'no'"
	
	if isRunning is "no" then
		display dialog "Jellyfin is not running." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
		return
	end if
	
	set confirmStop to button returned of (display dialog "Shut down Jellyfin server?" & return & return & "This will stop the server, caffeinate, and the watchdog. Your Mac will sleep normally again." buttons {"Cancel", "Stop"} default button "Cancel" with title "Jellyfin" with icon caution)
	
	if confirmStop is "Stop" then
		try
			do shell script "TOKEN=$(curl -s --max-time 5 -X POST http://localhost:8096/Users/AuthenticateByName -H 'Content-Type: application/json' -H 'X-Emby-Authorization: MediaBrowser Client=\"Control\", Device=\"Mac\", DeviceId=\"ctrl1\", Version=\"1.0\"' -d '{\"Username\": \"pjdruck\", \"Pw\": \"8544\"}' | python3 -c \"import sys,json; print(json.load(sys.stdin)['AccessToken'])\") && curl -s --max-time 5 -X POST 'http://localhost:8096/System/Shutdown' -H \"X-Emby-Token: $TOKEN\" 2>/dev/null; sleep 3; pkill -f 'Jellyfin Server' 2>/dev/null; pkill -f 'jellyfin-watchdog' 2>/dev/null; pkill -f 'caffeinate -s -m -i -w' 2>/dev/null; osascript -e 'tell application \"Jellyfin\" to quit' 2>/dev/null"
		end try
		
		display dialog "Jellyfin stopped. Your Mac will sleep normally now." buttons {"OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	end if
end stopServer

on troubleshoot()
	set results to ""
	
	-- Check Jellyfin running
	set isRunning to do shell script "pgrep -f 'Jellyfin Server' > /dev/null 2>&1 && echo 'yes' || echo 'no'"
	if isRunning is "yes" then
		set results to results & "✅  Jellyfin is running" & return
	else
		set results to results & "❌  Jellyfin is NOT running" & return
	end if
	
	-- Check server responding
	set isResponding to do shell script "curl -s -o /dev/null --connect-timeout 3 http://localhost:8096/web/index.html 2>/dev/null && echo 'yes' || echo 'no'"
	if isResponding is "yes" then
		set results to results & "✅  Server responding on port 8096" & return
	else
		set results to results & "❌  Server NOT responding" & return
	end if
	
	-- Check current mode
	set currentMode to do shell script "JF=\"$HOME/Library/Application Support/jellyfin\"; if [ -L \"$JF/data\" ]; then readlink \"$JF/data\" | grep -q 'Backup Plus' && echo 'Drive' || echo 'Unknown symlink'; else echo 'Travel (local)'; fi"
	set results to results & "⚙️  Mode: " & currentMode & return
	
	-- Check drive
	set hasDrive to do shell script "[ -d '/Volumes/Backup Plus/All Movies' ] && echo 'yes' || echo 'no'"
	if hasDrive is "yes" then
		set movieCount to do shell script "ls -d '/Volumes/Backup Plus/All Movies/'*/*/ 2>/dev/null | wc -l | tr -d ' '"
		set results to results & "✅  Hard drive mounted (" & movieCount & " movie folders)" & return
	else
		set results to results & "⚠️  Hard drive NOT mounted" & return
	end if
	
	-- Check WiFi
	set theIP to do shell script "ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo ''"
	if theIP is not "" then
		set results to results & "✅  WiFi connected (" & theIP & ")" & return
	else
		set results to results & "❌  Not connected to WiFi" & return
	end if
	
	-- Check caffeinate
	set hasCaff to do shell script "pgrep caffeinate > /dev/null 2>&1 && echo 'yes' || echo 'no'"
	if hasCaff is "yes" then
		set results to results & "✅  Sleep prevention active" & return
	else
		set results to results & "⚠️  Sleep prevention NOT active" & return
	end if
	
	set fixAction to button returned of (display dialog results buttons {"Fix Issues", "OK"} default button "OK" with title "Jellyfin Troubleshooter" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text))
	
	if fixAction is "Fix Issues" then
		if isRunning is "no" then
			do shell script "open -a Jellyfin"
			delay 5
		end if
		if isResponding is "no" and isRunning is "yes" then
			do shell script "pkill -f 'Jellyfin Server' 2>/dev/null; sleep 2; open -a Jellyfin"
			delay 5
		end if
		display dialog "Attempted fixes. Check again to verify." buttons {"Check Again", "OK"} default button "OK" with title "Jellyfin" with icon alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
		if button returned of result is "Check Again" then
			troubleshoot()
		end if
	end if
end troubleshoot

on checkTV()
	set appRes to (POSIX path of (path to me)) & "Contents/Resources/"
	set appIcon to alias (POSIX file "/Applications/Jellyfin.app/Contents/Resources/AppIcon.icns" as text)
	repeat
		-- Runs as the background job com.jellyfin.netcheck: macOS Local Network privacy blocks pings started by this app
		-- (it found 0 devices while the same script from a terminal found 7), and launchd jobs aren't blocked.
		set report to do shell script "OUT=$HOME/.jellyfin-netcheck.out; rm -f \"$OUT\"; launchctl kickstart -k gui/$(id -u)/com.jellyfin.netcheck >/dev/null 2>&1 || { echo 'Background check job is not installed (com.jellyfin.netcheck).'; echo '@@DETAILS@@'; echo '@@VERDICT@@ RED'; exit 0; }; for i in $(seq 1 60); do grep -q '@@VERDICT@@' \"$OUT\" 2>/dev/null && break; sleep 1; done; cat \"$OUT\" 2>/dev/null || { echo 'Check timed out.'; echo '@@DETAILS@@'; echo '@@VERDICT@@ RED'; }"
		set AppleScript's text item delimiters to "@@DETAILS@@"
		set summaryText to text item 1 of report
		set restText to text item 2 of report
		set AppleScript's text item delimiters to "@@VERDICT@@ "
		set detailsText to text item 1 of restText
		set verdict to text item 2 of restText
		set AppleScript's text item delimiters to ""
		if verdict is "GREEN" then
			set headline to "🟢  GREEN: safe to connect from the TV now."
		else if verdict is "YELLOW" then
			set headline to "🟡  Server is fine, but no device answered." & return & "Wake the TV/stick with its remote, then Check Again."
		else
			set headline to "🔴  Not ready. Fix the ❌ item below first."
		end if
		set choice to button returned of (display dialog headline & return & return & summaryText buttons {"Details", "Check Again", "OK"} default button "OK" with title "Jellyfin: TV Connection" with icon appIcon)
		if choice is "Details" then
			set choice to button returned of (display dialog detailsText buttons {"Check Again", "OK"} default button "OK" with title "Jellyfin: Device Details" with icon appIcon)
		end if
		if choice is "OK" then exit repeat
	end repeat
end checkTV
