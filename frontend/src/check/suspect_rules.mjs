// Made from suspect_rules.json. Edit that file, not this one.
export default {
 "note": "Shared by suspect.py and js/suspect.mjs. A rule counts when every pattern matches. Case is ignored.",
 "suspected": 7,
 "caution": 4,
 "rules": [
  {
   "id": "shadow-copies",
   "points": 10,
   "why": "deletes backups or turns off recovery",
   "all": [
    "vssadmin(\\.exe)?\\W{1,4}delete\\W{1,4}shadows|wmic(\\.exe)?\\W{1,4}shadowcopy\\W{1,4}delete|wbadmin(\\.exe)?\\W{1,4}delete\\W{1,4}(catalog|systemstatebackup)|recoveryenabled\\W{1,4}no\\b"
   ]
  },
  {
   "id": "security-off",
   "points": 10,
   "why": "turns off security software",
   "all": [
    "DisableRealtimeMonitoring\\W{1,4}(\\$?true|1)|Add-MpPreference\\s[^\\n]{0,80}-Exclusion|amsiInitFailed|\\bAmsiScanBuffer\\b|(sc|net)(\\.exe)?\\s+(stop|delete|config)\\s+\\\"?WinDefend"
   ]
  },
  {
   "id": "encoded-command",
   "points": 8,
   "why": "runs a hidden, encoded PowerShell command",
   "all": [
    "(powershell|pwsh)(\\.exe)?[^\\n]{0,200}\\s-e(nc?|ncodedcommand)?\\s+[\\\"']?[A-Za-z0-9+/=]{40}"
   ]
  },
  {
   "id": "download-and-run",
   "points": 5,
   "why": "downloads code and runs it straight away",
   "all": [
    "(\\biex\\b|invoke-expression)[^\\n]{0,120}(downloadstring|\\biwr\\b|\\birm\\b|invoke-webrequest|invoke-restmethod)|(downloadstring|\\biwr\\b|\\birm\\b|invoke-webrequest|invoke-restmethod)[^\\n]{0,200}\\|\\s*(iex\\b|invoke-expression)"
   ]
  },
  {
   "id": "pipe-to-shell",
   "points": 4,
   "why": "pipes a download into a shell",
   "all": [
    "\\b(curl|wget)\\b[^\\n|]{0,200}\\|\\s*(sudo\\s+)?(ba|z|da)?sh\\b"
   ]
  },
  {
   "id": "hidden-window",
   "points": 3,
   "why": "hides its window",
   "all": [
    "-w(in(dowstyle)?)?\\s+hid(den)?\\b"
   ]
  },
  {
   "id": "policy-bypass",
   "points": 2,
   "why": "skips PowerShell's script policy",
   "all": [
    "-e(xecutionpolicy|p|x)\\s+(bypass|unrestricted)\\b"
   ]
  },
  {
   "id": "system-tool-download",
   "points": 7,
   "why": "misuses a Windows tool to download",
   "all": [
    "certutil(\\.exe)?[^\\n]{0,60}-urlcache|mshta(\\.exe)?\\W{1,4}(https?:|javascript:|vbscript:)|regsvr32(\\.exe)?[^\\n]{0,60}/i:\\W{0,2}https?:|bitsadmin(\\.exe)?[^\\n]{0,40}/transfer"
   ]
  },
  {
   "id": "memory-load",
   "points": 7,
   "why": "decodes a program and loads it in memory",
   "all": [
    "FromBase64String",
    "Reflection\\.Assembly\\]?(::|\\.)Load\\b|\\[AppDomain\\]::CurrentDomain\\.Load"
   ]
  },
  {
   "id": "process-injection",
   "points": 10,
   "why": "writes code into another program",
   "all": [
    "\\bWriteProcessMemory\\b",
    "\\b(CreateRemoteThread|NtCreateThreadEx|QueueUserAPC|SetThreadContext)\\b"
   ]
  },
  {
   "id": "reverse-shell",
   "points": 10,
   "why": "opens a remote shell",
   "all": [
    "(ba)?sh\\s+-i\\s[^\\n]{0,20}/dev/tcp/|\\b(nc|ncat)(\\.exe)?\\s[^\\n]{0,60}\\s-e\\s+\\S*(sh|cmd|powershell)\\b|\\bos\\.dup2\\([^\\n]{0,60}fileno[\\s\\S]{0,300}(/bin/(ba)?sh|pty\\.spawn)"
   ]
  },
  {
   "id": "browser-passwords",
   "points": 7,
   "why": "reads saved browser passwords",
   "all": [
    "(Chrome|Chromium|Edge|Brave)[\\s\\S]{0,300}Login Data|\\blogins\\.json\\b[\\s\\S]{0,300}\\bkey[34]\\.db\\b",
    "CryptUnprotectData|\\bDPAPI\\b|os_crypt|key[34]\\.db"
   ]
  },
  {
   "id": "password-dump",
   "points": 10,
   "why": "dumps Windows passwords",
   "all": [
    "\\bsekurlsa\\b|comsvcs(\\.dll)?\\W{1,4}MiniDump|procdump[^\\n]{0,60}lsass"
   ]
  },
  {
   "id": "wallet-files",
   "points": 6,
   "why": "looks for crypto wallet files",
   "all": [
    "\\bwallet\\.dat\\b|nkbihfbeogaeaoehlefnkodbefgpgknn|Exodus[\\\\/]+exodus\\.wallet"
   ]
  },
  {
   "id": "chat-upload",
   "points": 3,
   "why": "can send data to a chat bot or webhook",
   "all": [
    "discord(app)?\\.com/api/webhooks/\\d|api\\.telegram\\.org/bot"
   ]
  },
  {
   "id": "key-logging",
   "points": 5,
   "why": "records key presses system-wide",
   "all": [
    "\\bGetAsyncKeyState\\b|\\bSetWindowsHookEx[AW]?\\b|pynput[\\s\\S]{0,200}keyboard[\\s\\S]{0,60}Listener"
   ]
  },
  {
   "id": "autostart",
   "points": 3,
   "why": "adds itself to startup",
   "all": [
    "CurrentVersion\\\\+Run(Once)?\\b",
    "\\breg(\\.exe)?\\s+add\\b|RegWrite|SetValueEx|(New|Set)-ItemProperty"
   ]
  },
  {
   "id": "coin-miner",
   "points": 9,
   "why": "mines cryptocurrency",
   "all": [
    "stratum\\+(tcp|ssl)://|\\bcoinhive\\b|\\bcryptonight\\b|\\bxmrig\\b"
   ]
  },
  {
   "id": "wallet-drain",
   "points": 6,
   "why": "asks a crypto wallet to approve or send funds",
   "all": [
    "eth_sendTransaction|\\bsetApprovalForAll\\b|\\bsignAllTransactions\\b|\\beth_signTypedData"
   ]
  },
  {
   "id": "js-hidden-eval",
   "points": 8,
   "why": "decodes hidden JavaScript and runs it",
   "all": [
    "\\b(eval|(?<!\\.)Function)\\s*\\(\\s*(window\\.)?(atob|unescape|decodeURIComponent)\\s*\\(|\\beval\\s*\\(\\s*String\\.fromCharCode"
   ]
  },
  {
   "id": "js-packed",
   "points": 4,
   "why": "JavaScript is packed to hide what it does",
   "all": [
    "eval\\(function\\(p,a,c,k,e,[dr]\\)"
   ]
  },
  {
   "id": "script-host",
   "points": 5,
   "why": "uses Windows scripting to run commands and fetch files",
   "all": [
    "WScript\\.Shell",
    "MSXML2\\.(Server)?XMLHTTP|WinHttp\\.WinHttpRequest",
    "ADODB\\.Stream|\\.(Run|Exec)\\b"
   ]
  },
  {
   "id": "cookie-send",
   "points": 7,
   "why": "sends cookies or saved data to another site",
   "all": [
    "(fetch|sendBeacon|XMLHttpRequest|new Image|WebSocket)\\b[^\\n]{0,160}https?:[^\\n]{0,160}(document\\.cookie|JSON\\.stringify\\(\\s*localStorage)"
   ]
  },
  {
   "id": "remote-code",
   "points": 5,
   "why": "loads and runs code from another site",
   "all": [
    "importScripts\\s*\\(\\s*[\\\"'`]https?:|\\bimport\\s*\\(\\s*[\\\"'`]https?:|\\beval\\s*\\(\\s*await\\b"
   ]
  },
  {
   "id": "pdf-launch",
   "points": 8,
   "why": "PDF starts a program",
   "all": [
    "^%PDF-",
    "/Launch\\b[\\s\\S]{0,200}/(F|Win)\\b"
   ]
  },
  {
   "id": "pdf-autorun",
   "points": 5,
   "why": "PDF runs JavaScript when opened",
   "all": [
    "^%PDF-",
    "/(OpenAction|AA)\\b",
    "/(JavaScript|JS)\\b"
   ]
  },
  {
   "id": "test-virus",
   "points": 10,
   "why": "is the harmless EICAR antivirus test file",
   "all": [
    "^X5O!P%@AP\\[4\\\\PZX54\\(P\\^\\)7CC\\)7\\}\\$EICAR"
   ]
  }
 ]
};
