# The Backroom agent

The agent is a small program that tells Backroom what a computer is and what's installed on it. It runs once a day and never changes anything on the machine.

## What it sends

| | |
| --- | --- |
| Computer | Host name, manufacturer, model, serial number, chassis type |
| Hardware | Processor, cores, memory, disks with size and free space |
| System | Operating system, version and build, time since start-up |
| Network | Adapter names, MAC and IPv4 addresses |
| Software | Name, version and publisher of each installed app |
| Sign-in | The user name of whoever signed in last |

It doesn't read files, browsing, email, documents or keystrokes, and it can't run commands sent from the server: there's no code in it that could. Run `backroom-agent show` on any machine to see exactly what it would send.

## How it connects

1. In **Assets › Agents**, make an enrolment token. Tokens expire and can be limited to a number of computers, so a leaked one is of little use.
2. The install command enrols the computer with that token and gets its own key back. The key is stored readable only by the system account.
3. Once a day the agent sends a fresh report with that key. Revoke a computer in Backroom and its key stops working at once.

The agent finds the computer's existing record by serial number, then by host name, and only makes a new one when neither matches. Serial numbers that are placeholders, such as "To be filled by O.E.M.", are ignored.

## Installing

Use the address people use for Backroom, over HTTPS, so nobody can swap the download. The **Agents** page fills these in for you, with your token.

**Windows** (PowerShell as administrator). Runs as a scheduled task under SYSTEM.

```powershell
& ([scriptblock]::Create((iwr https://itsm.example.com/api/v1/agent/downloads/install-windows.ps1 -UseBasicParsing))) -Server https://itsm.example.com -Token bke_...
```

**macOS** (Terminal). Runs as a launch daemon.

```sh
curl -fsSL https://itsm.example.com/api/v1/agent/downloads/install-macos.sh | sudo sh -s -- --server https://itsm.example.com --token bke_...
```

**Linux** (systemd). Runs as a hardened service with a read-only view of the system.

```sh
curl -fsSL https://itsm.example.com/api/v1/agent/downloads/install-linux.sh | sudo sh -s -- --server https://itsm.example.com --token bke_...
```

To roll it out to many machines, push the same command with Intune, Group Policy, Jamf or Ansible. One token can enrol as many computers as you allow.

### Unsigned builds

The binaries aren't code-signed yet. Windows SmartScreen and macOS Gatekeeper may warn about them when run by hand; the install scripts above don't trigger those warnings. Each release lists SHA-256 checksums in `backroom-agent-SHA256SUMS`, served next to the binaries. The install scripts check every download against that list and stop if anything differs. The list comes from the same server, so it catches damaged files; it is HTTPS that stops someone on the network from swapping them. That is why the scripts refuse a plain `http://` address unless you add `--allow-http` (`-AllowHttp` on Windows).

## Removing it

```sh
# Linux
sudo systemctl disable --now backroom-agent && sudo rm /usr/local/bin/backroom-agent /etc/systemd/system/backroom-agent.service && sudo rm -rf /etc/backroom-agent
# macOS
sudo launchctl bootout system /Library/LaunchDaemons/com.backroom.agent.plist && sudo rm /Library/LaunchDaemons/com.backroom.agent.plist /usr/local/bin/backroom-agent && sudo rm -rf "/Library/Application Support/Backroom"
```

```powershell
# Windows
Unregister-ScheduledTask -TaskName 'Backroom agent' -Confirm:$false; Remove-Item -Recurse "$env:ProgramFiles\Backroom", "$env:ProgramData\Backroom"
```

Then revoke the computer in **Agents** so its key can't be used again.

## Licence check

On **Assets › Software**, give each licensed product a match pattern, such as `adobe acrobat`. Backroom counts the computers with a matching install and compares them with the seats on your licences: over, unlicensed, spare or covered.
