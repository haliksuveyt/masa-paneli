"""Masa paneli sunucusu — yalnız Python standart kütüphanesi (Windows).

Metrikleri SSE ile yayınlar, birkaç sabit kontrolü (medya, ses, kısayol, kilit) kabul eder.
Dinlediği adresler: 127.0.0.1 ve (varsa) Tailscale IPv4. Yetki: .env'deki PANEL_TOKEN
-> /?t=TOKEN ile bir kez girilir, HttpOnly çerez olarak saklanır.

Kasıtlı olarak YAPMADIKLARI: Claude kimlik dosyalarını (.credentials.json) okumaz,
oturum dosyalarının içeriğini okumaz (yalnız ad + değişme zamanı), izin istemlerine
uzaktan cevap vermez, rastgele komut çalıştırmaz (yalnız config.json'daki kısayollar).
"""
import base64
import collections
import ctypes
import ctypes.wintypes as wt
import hashlib
import hmac
import json
import os
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ENV = ROOT / ".env"
CONFIG = ROOT / "config.json"
CONFIG_LOCAL = ROOT / "config.local.json"  # kişisel ayarlar (git dışı), config.json'un üstüne yazılır
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
NCPU = os.cpu_count() or 1
HIST = 120  # sn cinsinden grafik geçmişi

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)
iphlp = ctypes.WinDLL("iphlpapi")


def log(*a):
    if sys.stdout:  # pythonw altında stdout yok
        print("[panel]", *a, flush=True)


# ---------------------------------------------------------------- ayarlar
def load_token():
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith("PANEL_TOKEN="):
                tok = line.split("=", 1)[1].strip()
                if tok:
                    return tok
    tok = secrets.token_urlsafe(24)
    with ENV.open("a", encoding="utf-8") as f:
        f.write(f"PANEL_TOKEN={tok}\n")
    log("Yeni token üretildi -> .env")
    return tok


def load_config():
    cfg = {"port": 8765, "bind_tailscale": True, "local_no_token": True, "shortcuts": []}
    for f in (CONFIG, CONFIG_LOCAL):
        if f.exists():
            cfg.update(json.loads(f.read_text(encoding="utf-8")))
    return cfg


def tailscale_ip():
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True,
                             timeout=5, creationflags=NO_WINDOW).stdout.strip().splitlines()
        ip = out[0].strip() if out else ""
        return ip if ip.startswith("100.") else ""
    except Exception:
        return ""


# ---------------------------------------------------------------- Win32 imzaları
class FILETIME(ctypes.Structure):
    _fields_ = [("lo", wt.DWORD), ("hi", wt.DWORD)]


def _ft(f):
    return (f.hi << 32) | f.lo


class MEMSTAT(ctypes.Structure):
    _fields_ = [("len", wt.DWORD), ("load", wt.DWORD), ("total", ctypes.c_ulonglong),
                ("avail", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong),
                ("apf", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong),
                ("av", ctypes.c_ulonglong), ("aev", ctypes.c_ulonglong)]


class POWERSTAT(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("pct", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("life", wt.DWORD), ("full", wt.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [
        (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize",
                                       "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                                       "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                       "PagefileUsage", "PeakPagefileUsage")]


k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(FILETIME)] * 4
k32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
k32.GetTickCount64.restype = ctypes.c_ulonglong
u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]


# ---------------------------------------------------------------- CPU / RAM / pil
_last_cpu = None


def cpu_percent():
    global _last_cpu
    idle, kern, user = FILETIME(), FILETIME(), FILETIME()
    k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
    cur = (_ft(idle), _ft(kern), _ft(user))
    pct = None
    if _last_cpu:
        di, dk, du = (c - p for c, p in zip(cur, _last_cpu))
        total = dk + du  # kernel süresi idle'ı içerir
        pct = round(100.0 * (total - di) / total, 1) if total else 0.0
    _last_cpu = cur
    return pct


def memory():
    m = MEMSTAT()
    m.len = ctypes.sizeof(MEMSTAT)
    k32.GlobalMemoryStatusEx(ctypes.byref(m))
    used = m.total - m.avail
    return {"used_gb": round(used / 2**30, 1), "total_gb": round(m.total / 2**30, 1),
            "pct": round(100 * used / m.total, 1)}


def battery():
    p = POWERSTAT()
    if not k32.GetSystemPowerStatus(ctypes.byref(p)) or p.flag == 128 or p.pct == 255:
        return None  # pil yok / bilinmiyor
    return {"pct": p.pct, "ac": p.ac == 1, "charging": bool(p.flag & 8),
            "mins": p.life // 60 if p.life != 0xFFFFFFFF else None, "saver": bool(p.saver)}


def uptime_s():
    return int(k32.GetTickCount64() // 1000)


# ---------------------------------------------------------------- disk
def disks():
    out = []
    mask = k32.GetLogicalDrives()
    for i in range(26):
        if not mask & (1 << i):
            continue
        root = f"{chr(65 + i)}:\\"
        if k32.GetDriveTypeW(root) != 3:  # yalnız sabit diskler
            continue
        try:
            u = shutil.disk_usage(root)
        except OSError:
            continue
        out.append({"name": root[:2], "used_gb": round(u.used / 2**30),
                    "total_gb": round(u.total / 2**30), "pct": round(100 * u.used / u.total, 1)})
    return out


# ---------------------------------------------------------------- ağ (GetIfTable)
class MIB_IFROW(ctypes.Structure):
    _fields_ = [("wszName", wt.WCHAR * 256), ("dwIndex", wt.DWORD), ("dwType", wt.DWORD),
                ("dwMtu", wt.DWORD), ("dwSpeed", wt.DWORD), ("dwPhysAddrLen", wt.DWORD),
                ("bPhysAddr", ctypes.c_ubyte * 8), ("dwAdminStatus", wt.DWORD),
                ("dwOperStatus", wt.DWORD), ("dwLastChange", wt.DWORD),
                ("dwInOctets", wt.DWORD), ("dwInUcastPkts", wt.DWORD),
                ("dwInNUcastPkts", wt.DWORD), ("dwInDiscards", wt.DWORD),
                ("dwInErrors", wt.DWORD), ("dwInUnknownProtos", wt.DWORD),
                ("dwOutOctets", wt.DWORD), ("dwOutUcastPkts", wt.DWORD),
                ("dwOutNUcastPkts", wt.DWORD), ("dwOutDiscards", wt.DWORD),
                ("dwOutErrors", wt.DWORD), ("dwOutQLen", wt.DWORD),
                ("dwDescrLen", wt.DWORD), ("bDescr", ctypes.c_ubyte * 256)]


def _net_counters():
    size = wt.ULONG(0)
    iphlp.GetIfTable(None, ctypes.byref(size), False)
    buf = ctypes.create_string_buffer(size.value)
    if iphlp.GetIfTable(buf, ctypes.byref(size), False) != 0:
        return {}
    n = ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0]
    rows = ctypes.cast(ctypes.addressof(buf) + 4, ctypes.POINTER(MIB_IFROW * n)).contents
    seen, res = set(), {}
    for r in rows:
        # 6 = ethernet, 71 = wifi; 5 = bağlı. Filtre sürücüleri aynı sayaçları
        # tekrarladığı için MAC ile tekilleştir.
        if r.dwType not in (6, 71) or r.dwOperStatus != 5 or not (r.dwInOctets or r.dwOutOctets):
            continue
        mac = bytes(r.bPhysAddr[: r.dwPhysAddrLen])
        if mac in seen:
            continue
        seen.add(mac)
        res[mac] = (r.dwInOctets, r.dwOutOctets)
    return res


_last_net = None


def network():
    global _last_net
    now, cur = time.monotonic(), _net_counters()
    rx = tx = 0.0
    if _last_net:
        t0, prev = _last_net
        dt = max(now - t0, 1e-3)
        for mac, (i, o) in cur.items():
            if mac in prev:
                pi, po = prev[mac]
                rx += ((i - pi) % 2**32) / dt
                tx += ((o - po) % 2**32) / dt
    _last_net = (now, cur)
    return {"rx_kbs": round(rx / 1024, 1), "tx_kbs": round(tx / 1024, 1)}


# ---------------------------------------------------------------- GPU
_gpu = {"ok": False}


def gpu_loop():
    q = "utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw,clocks.gr,fan.speed,name"

    def num(s):
        try:
            return float(s)
        except ValueError:
            return None

    while True:
        try:
            out = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5,
                                 creationflags=NO_WINDOW).stdout.strip().splitlines()[0]
            f = [x.strip() for x in out.split(",")]
            _gpu.update(ok=True, load=num(f[0]), temp=num(f[1]), mem_used=num(f[2]),
                        mem_total=num(f[3]), power=num(f[4]), clock=num(f[5]), fan=num(f[6]),
                        name=f[7])
        except Exception as e:
            _gpu.update(ok=False, err=str(e)[:80])
        time.sleep(2)


# ---------------------------------------------------------------- medya + ses (PowerShell yardımcısı)
_media = {"ok": False}
_art = {"key": None, "bytes": b"", "type": "image/jpeg", "etag": ""}
_media_proc = None
_media_lock = threading.Lock()
_settings = {"art_lookup": True}

# Kapak yedeği: Spotify bazı parçalarda Windows'a kapak vermiyor (Thumbnail boş).
# O zaman yalnız "sanatçı + şarkı adı" ile Deezer, bulunamazsa iTunes aranır.
# Gönderilen tek şey bu iki metin; sonuç bellekte tutulur (diske yazılmaz).
_art_cache = collections.OrderedDict()  # key -> (bytes, type) | None (bulunamadı)
_art_pending = set()
_art_lock = threading.Lock()
UA = {"User-Agent": "masa-paneli/1.0"}


def _norm(t):
    return "".join(ch for ch in (t or "").casefold() if ch.isalnum())


def _artist_ok(want, got):
    """Sanatçılardan biri eşleşiyor mu ("UZI, Motive" gibi çoklu ad olabilir)."""
    g = _norm(got)
    for part in want.replace("&", ",").replace(" feat.", ",").replace(" ft.", ",").split(","):
        n = _norm(part)
        if n and g and (n in g or g in n):
            return True
    return False


def _get_json(url):
    with urlopen(Request(url, headers=UA), timeout=6) as r:
        return json.loads(r.read().decode("utf-8"))


def _find_cover_url(artist, title):
    q = f"{artist.split(',')[0]} {title}"
    try:
        d = _get_json("https://api.deezer.com/search?" + urlencode({"q": q, "limit": 5}))
        for x in d.get("data", []):
            if _artist_ok(artist, x.get("artist", {}).get("name")):
                u = x.get("album", {}).get("cover_big")
                if u:
                    return u
    except Exception as e:
        log("deezer:", str(e)[:80])
    try:
        d = _get_json("https://itunes.apple.com/search?" + urlencode(
            {"term": q, "entity": "song", "limit": 5, "country": "TR"}))
        for x in d.get("results", []):
            if _artist_ok(artist, x.get("artistName")) and x.get("artworkUrl100"):
                return x["artworkUrl100"].replace("100x100bb", "600x600bb")
    except Exception as e:
        log("itunes:", str(e)[:80])
    return None


def _set_art(key, raw, typ):
    _art.update(key=key, bytes=raw, type=typ,
                etag=hashlib.sha1(raw).hexdigest()[:12] if raw else "")


def _lookup_art(key, artist, title):
    res = None
    try:
        u = _find_cover_url(artist, title)
        if u and u.startswith("https://"):
            with urlopen(Request(u, headers=UA), timeout=8) as r:
                typ = (r.headers.get("Content-Type") or "").split(";")[0]
                raw = r.read(2 * 1024 * 1024 + 1)
            if typ in ("image/jpeg", "image/png") and 0 < len(raw) <= 2 * 1024 * 1024:
                res = (raw, typ)
    except Exception as e:
        log("kapak:", str(e)[:80])
    with _art_lock:
        _art_pending.discard(key)
        _art_cache[key] = res
        while len(_art_cache) > 300:
            _art_cache.popitem(last=False)
        if res and _art["key"] == key and not _art["bytes"]:
            _set_art(key, *res)


def _art_fallback(key, artist, title):
    """SMTC kapak vermediyse önbellekten koy ya da arka planda ara."""
    if not (_settings["art_lookup"] and key and artist and title):
        return
    with _art_lock:
        if key in _art_cache:
            if _art_cache[key]:
                _set_art(key, *_art_cache[key])
            return
        if key in _art_pending:
            return
        _art_pending.add(key)
    threading.Thread(target=_lookup_art, args=(key, artist, title), daemon=True).start()


def media_loop():
    global _media_proc
    script = ROOT / "server" / "media.ps1"
    while True:
        try:
            p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                  "-File", str(script), "-ParentPid", str(os.getpid())],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                                 encoding="utf-8", errors="replace", bufsize=1)
            _media_proc = p
            for line in p.stdout:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                art = d.pop("art", None)
                if art is not None:  # parça değişti (ya da kapak geç geldi)
                    raw = base64.b64decode(art) if art else b""
                    with _art_lock:
                        _set_art(d.get("key"), raw,
                                 "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg")
                    if not raw:
                        _art_fallback(d.get("key"), d.get("artist"), d.get("title"))
                d["art"] = _art["etag"]
                d["t_ms"] = int(time.time() * 1000)
                _media.clear()
                _media.update(d)
            p.wait()
        except Exception as e:
            _media.update(ok=False, err=str(e)[:80])
        _media_proc = None
        time.sleep(3)  # yardımcı çökerse yeniden başlat


def media_cmd(line):
    p = _media_proc
    if not p or p.poll() is not None:
        return False
    with _media_lock:
        try:
            p.stdin.write(line + "\n")
            p.stdin.flush()
            return True
        except OSError:
            return False


# yardımcı yoksa yedek: medya tuşları
VK = {"toggle": 0xB3, "next": 0xB0, "prev": 0xB1, "volup": 0xAF, "voldown": 0xAE, "mute": 0xAD}


def press(vk):
    u32.keybd_event(vk, 0, 0, 0)
    u32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


# ---------------------------------------------------------------- süreçler + Claude Code
def _iter_procs():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == wt.HANDLE(-1).value:
        return
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    try:
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            yield e.th32ProcessID, e.szExeFile
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)


def _proc_path(h):
    buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
    return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""


_procs = {"by_cpu": [], "by_mem": [], "count": 0}
_claude = {"cli_processes": 0, "recent": []}


def procs_loop():
    prev, t_prev = {}, time.monotonic()
    while True:
        now = time.monotonic()
        dt = max(now - t_prev, 0.1)
        cur, groups, claude_cli, count = {}, {}, 0, 0
        c, x, k, u = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        for pid, name in _iter_procs():
            if pid == 0:
                continue
            count += 1
            h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                if not k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(k), ctypes.byref(u)):
                    continue
                total = _ft(k) + _ft(u)
                ws = pmc.WorkingSetSize if k32.K32GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb) else 0
                if name.lower() == "claude.exe" and "windowsapps" not in _proc_path(h).lower():
                    claude_cli += 1  # masaüstü uygulamasının kendisi değil, CLI
            finally:
                k32.CloseHandle(h)
            key = (pid, _ft(c))
            cur[key] = total
            d = total - prev.get(key, total)
            g = groups.setdefault(name[:-4] if name.lower().endswith(".exe") else name, [0, 0, 0])
            g[0] += d
            g[1] += ws
            g[2] += 1
        prev, t_prev = cur, now
        rows = [{"name": n, "cpu": round(100 * v[0] / (dt * 1e7 * NCPU), 1),
                 "mem_mb": round(v[1] / 2**20), "n": v[2]} for n, v in groups.items()]
        _procs.update(by_cpu=sorted(rows, key=lambda r: -r["cpu"])[:8],
                      by_mem=sorted(rows, key=lambda r: -r["mem_mb"])[:8], count=count)
        _claude["cli_processes"] = claude_cli
        time.sleep(2)


def _pretty_project(dirname):
    # "C--Users-ad-Projeler-proje" -> "Projeler/proje" (yaklaşık; ad ayrıştırması)
    parts = [p for p in dirname.split("-") if p]
    if len(parts) >= 3 and parts[1].lower() == "users":
        parts = parts[3:]
    return "/".join(parts[-2:]) if parts else dirname


def claude_loop():
    """Yalnız dosya adı + değişme zamanı; içerik okunmaz."""
    base = Path.home() / ".claude" / "projects"
    while True:
        now, items = time.time(), []
        try:
            for proj in base.iterdir() if base.is_dir() else []:
                if not proj.is_dir():
                    continue
                for f in proj.glob("*.jsonl"):
                    try:
                        age = now - f.stat().st_mtime
                    except OSError:
                        continue
                    if age < 12 * 3600:
                        items.append({"project": _pretty_project(proj.name), "id": f.stem[:8],
                                      "age_s": int(age)})
        except OSError:
            pass
        items.sort(key=lambda r: r["age_s"])
        _claude["recent"] = items[:10]
        _claude["active"] = sum(1 for r in items if r["age_s"] < 120)
        time.sleep(5)


# ---------------------------------------------------------------- sistem eylemleri
def sys_action(act):
    if act == "lock":
        return bool(u32.LockWorkStation())
    if act == "screen_off":
        # HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2 = kapat (fare/klavye açar)
        return bool(u32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2))
    return False


def run_shortcut(cfg, sid):
    for s in cfg["shortcuts"]:
        if s.get("id") == sid:
            os.startfile(os.path.expandvars(s["target"]))
            return True
    return False


# ---------------------------------------------------------------- yayın
_subs = set()
_subs_lock = threading.Lock()
_snapshot = {}
_disks = []
_hist = {k: collections.deque(maxlen=HIST) for k in ("cpu", "mem", "gpu", "rx", "tx")}


def broadcast_loop():
    tick = 0
    host = socket.gethostname()
    while True:
        if tick % 30 == 0:
            _disks[:] = disks()
        cpu, mem, net = cpu_percent(), memory(), network()
        if cpu is not None:
            _hist["cpu"].append(cpu)
            _hist["mem"].append(mem["pct"])
            _hist["gpu"].append(_gpu.get("load") or 0)
            _hist["rx"].append(net["rx_kbs"])
            _hist["tx"].append(net["tx_kbs"])
        snap = {"t": datetime.now().isoformat(timespec="seconds"), "host": host,
                "cpu": cpu, "mem": mem, "disks": list(_disks), "net": net, "gpu": dict(_gpu),
                "media": dict(_media), "claude": dict(_claude), "procs": dict(_procs),
                "battery": battery(), "uptime_s": uptime_s()}
        _snapshot.clear()
        _snapshot.update(snap)
        data = json.dumps(snap, ensure_ascii=False)
        with _subs_lock:
            for q in list(_subs):
                try:
                    q.put_nowait(data)
                except queue.Full:
                    pass
        tick += 1
        time.sleep(1)


# ---------------------------------------------------------------- HTTP
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/json",
        ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml",
        ".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg"}


_pair = {"code": None, "exp": 0.0, "tries": 0}
_pair_lock = threading.Lock()
PAIR_TTL, PAIR_TRIES = 300, 5


def pair_new():
    with _pair_lock:
        _pair.update(code=f"{secrets.randbelow(10**6):06d}", exp=time.time() + PAIR_TTL, tries=0)
        return {"code": _pair["code"], "ttl": PAIR_TTL}


def pair_check(code):
    """Tek kullanımlık, 5 dk geçerli, 5 yanlış denemede iptal."""
    with _pair_lock:
        if not _pair["code"] or time.time() > _pair["exp"]:
            _pair["code"] = None
            return False
        if hmac.compare_digest(str(code).strip(), _pair["code"]):
            _pair["code"] = None
            return True
        _pair["tries"] += 1
        if _pair["tries"] >= PAIR_TRIES:
            _pair["code"] = None
        return False


def make_handler(token, cfg):
    cookie = f"panel={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"

    class H(BaseHTTPRequestHandler):
        server_version = "masa-paneli"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *a):
            pass  # token'lı URL'ler loglanmasın

        def _local(self):
            # Aynı bilgisayardaki tarayıcı: kaynak 127.0.0.1, Host da yerel olmalı
            # (DNS rebinding'e karşı) ve vekil başlığı olmamalı (tailscale serve vb.).
            if not cfg.get("local_no_token", True) or self.client_address[0] != "127.0.0.1":
                return False
            host = self.headers.get("Host", "")
            if host not in (f"127.0.0.1:{cfg['port']}", f"localhost:{cfg['port']}"):
                return False
            # tailscale serve isteği 127.0.0.1'den getirir ama Host'u korur ve bu başlıkları ekler.
            return not any(self.headers.get(h) for h in
                           ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "Forwarded",
                            "Tailscale-User-Login", "Tailscale-User-Name", "X-Real-IP"))

        def _authed(self):
            if self._local():
                return True
            for part in self.headers.get("Cookie", "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "panel" and hmac.compare_digest(v.encode(), token.encode()):
                    return True
            return False

        def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            extra = extra or {}
            extra.setdefault("Cache-Control", "no-store")
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            if body and self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj):
            self._send(200, json.dumps(obj, ensure_ascii=False).encode(), MIME[".json"])

        def do_GET(self):
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path == "/" and "t" in qs:
                if hmac.compare_digest(qs["t"][0].encode(), token.encode()):
                    return self._send(302, extra={"Location": "/", "Set-Cookie": cookie})
                return self._send(403, "Geçersiz anahtar".encode())
            if u.path == "/eslestir.html" and not self._local():
                return self._send(404)  # kod sayfası yalnız bu PC'den açılır
            if u.path == "/api/pair/new":
                if not self._local():
                    return self._send(404)
                return self._json(dict(pair_new(), urls=cfg.get("phone_urls", [])))
            if u.path.startswith("/api/"):
                if not self._authed():
                    return self._send(401)
                if u.path == "/api/stream":
                    return self._stream()
                if u.path == "/api/state":
                    return self._json({"snapshot": _snapshot, "hist": {k: list(v) for k, v in _hist.items()},
                                       "ncpu": NCPU,
                                       "shortcuts": [{"id": s["id"], "label": s.get("label", s["id"]),
                                                      "icon": s.get("icon", ""), "color": s.get("color", "")}
                                                     for s in cfg["shortcuts"]]})
                if u.path == "/api/art":
                    if not _art["bytes"]:
                        return self._send(404)
                    return self._send(200, _art["bytes"], _art["type"],
                                      {"Cache-Control": "private, max-age=86400"})
                return self._send(404)
            # statik dosyalar (sırrı yok, yetkisiz servis edilir)
            name = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
            f = (WEB / name).resolve()
            if name == "tema/tema.css" and not f.is_file():  # yerel tema isteğe bağlı
                return self._send(200, b"", MIME[".css"], {"Cache-Control": "no-cache"})
            if WEB.resolve() not in f.parents or not f.is_file():
                return self._send(404)
            self._send(200, f.read_bytes(), MIME.get(f.suffix, "application/octet-stream"),
                       {"Cache-Control": "no-cache"})

        def do_POST(self):
            u = urlparse(self.path)
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            raw = self.rfile.read(n) if n else b""
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                return self._send(400)
            if u.path == "/api/pair":
                if self.headers.get("X-Panel") == "1" and pair_check(body.get("code", "")):
                    return self._send(204, extra={"Set-Cookie": cookie})
                time.sleep(1)  # tahmin denemelerini yavaşlat
                return self._send(403)
            # Çerez + özel başlık: başka sitelerden gelen sahte istekleri (CSRF) keser.
            if not self._authed() or self.headers.get("X-Panel") != "1":
                return self._send(401)
            act = str(body.get("action", ""))
            if u.path == "/api/media":
                if act in ("toggle", "next", "prev", "volup", "voldown", "mute"):
                    if not media_cmd(act):
                        press(VK[act])
                    return self._send(204)
                if act == "seek":
                    pos = float(body.get("pos", 0))
                    return self._send(204 if media_cmd(f"seek {max(0.0, pos):.1f}") else 503)
                if act == "vol":
                    lvl = max(0, min(100, int(body.get("level", 0))))
                    return self._send(204 if media_cmd(f"vol {lvl}") else 503)
            if u.path == "/api/sys" and act in ("lock", "screen_off"):
                return self._send(204 if sys_action(act) else 500)
            if u.path == "/api/shortcut" and run_shortcut(cfg, body.get("id")):
                return self._send(204)
            return self._send(400)

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            q = queue.Queue(maxsize=5)
            with _subs_lock:
                _subs.add(q)
            try:
                self.wfile.write(b"retry: 2000\n\n")
                while True:
                    try:
                        data = q.get(timeout=15)
                        self.wfile.write(f"data: {data}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (ConnectionError, OSError):
                pass
            finally:
                with _subs_lock:
                    _subs.discard(q)

    return H


def main():
    token, cfg = load_token(), load_config()
    _settings["art_lookup"] = bool(cfg.get("art_lookup", True))
    for fn in (gpu_loop, media_loop, procs_loop, claude_loop, broadcast_loop):
        threading.Thread(target=fn, daemon=True).start()
    H = make_handler(token, cfg)
    servers = {}

    def try_bind(addr):
        try:
            srv = ThreadingHTTPServer((addr, cfg["port"]), H)
        except OSError:
            return False
        srv.daemon_threads = True
        servers[addr] = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        log(f"http://{addr}:{cfg['port']}/")
        return True

    if not try_bind("127.0.0.1"):
        log(f"{cfg['port']} portu dolu; sunucu zaten çalışıyor olabilir.")
        return 1
    log("Telefonda ilk açılış: http://<tailscale-ip>:%d/?t=<.env'deki PANEL_TOKEN>" % cfg["port"])
    warned = False
    try:
        while True:
            # Tailscale kapalıysa adres arayüzde yoktur; açılınca kendiliğinden bağlan.
            if cfg.get("bind_tailscale", True):
                ip = tailscale_ip()
                if ip and ip not in servers and not try_bind(ip) and not warned:
                    log("Tailscale kapalı; açılınca bağlanacak")
                    warned = True
            time.sleep(30)
    except KeyboardInterrupt:
        for s in servers.values():
            s.shutdown()


if __name__ == "__main__":
    sys.exit(main())
