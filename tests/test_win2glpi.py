"""Offline tests: python3 tests/test_win2glpi.py (needs openssl; no root, no GLPI)."""
import base64, builtins, http.server, importlib.machinery, importlib.util, json, os, re
import ssl, struct, subprocess, tempfile, threading, unittest, urllib.parse
from unittest import mock

PROG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "../config/includes.chroot/usr/local/sbin/win2glpi")
loader = importlib.machinery.SourceFileLoader("win2glpi", PROG)
w = importlib.util.module_from_spec(importlib.util.spec_from_loader("win2glpi", loader))
import sys; sys.dont_write_bytecode = True
loader.exec_module(w)
ploader = importlib.machinery.SourceFileLoader("panel2glpi", os.path.join(os.path.dirname(PROG), "panel2glpi"))
panel = importlib.util.module_from_spec(importlib.util.spec_from_loader("panel2glpi", ploader))
ploader.exec_module(panel)


def encode_key(key, win8):
    k = key.replace("-", "")
    if win8:
        i = k.index("N"); k = w.KEY_CHARS[i] + k[:i] + k[i + 1:]
    n = 0
    for c in k: n = n * 24 + w.KEY_CHARS.index(c)
    raw = bytearray(n.to_bytes(15, "little"))
    if win8: raw[14] |= 8
    return bytes(52) + bytes(raw) + bytes(97)


# --- fake hivex with the real module's method names -------------------------
sz = lambda s: (1, (s + "\0").encode("utf-16-le"))
dw = lambda n: (4, struct.pack("<I", n))
KEY = "BCDFG-HJKNP-QRTVW-XY234-6789B"


def app(name, ver="1.0", pub="Contoso", **kw):
    return {"_v": {"DisplayName": sz(name), "DisplayVersion": sz(ver), "Publisher": sz(pub), **kw}}


UN = {"Microsoft": {"Windows": {"CurrentVersion": {"Uninstall": {
    "a": app("7-Zip & Tools", InstallDate=sz("20250131")), "b": app("Hidden", SystemComponent=dw(1)),
    "c": app("Patch", ParentKeyName=sz("a")), "d": {"_v": {}}, "e": app("Bad item")}}}}}
NT = {"_v": {"ProductName": sz("Windows 10 Pro"), "CurrentBuild": sz("26100"), "UBR": dw(42),
      "CurrentMajorVersionNumber": dw(10), "CurrentMinorVersionNumber": dw(0),
      "DisplayVersion": sz("24H2"), "EditionID": sz("Professional"), "ProductId": sz("00330-1"),
      "InstallDate": dw(1735689600), "DigitalProductId": (3, encode_key(KEY, True))},
      "SoftwareProtectionPlatform": {"_v": {
          "BackupProductKeyDefault": sz("AAAAA-AAAAA-AAAAA-AAAAA-3V66T")}}}
SOFT = json.loads("{}"); SOFT.update({"Microsoft": {
    "Windows": UN["Microsoft"]["Windows"], "Windows NT": {"CurrentVersion": NT}},
    "WOW6432Node": {"Microsoft": {"Windows": {"CurrentVersion": {"Uninstall": {
        "x": app("Reader", "2.0", "Adobe")}}}}}})
SYS = {"Select": {"_v": {"Current": dw(2)}}, "ControlSet002": {
    "Services": {"Tcpip": {"Parameters": {"_v": {"NV Hostname": sz("ACCT-PC-01")}}}},
    "Control": {"Session Manager": {"Environment": {"_v": {"PROCESSOR_ARCHITECTURE": sz("AMD64")}}}}}}
USER = {"Software": {"Microsoft": {"Windows": {"CurrentVersion": {"Uninstall": {
    "z": app("Teams", "9", "Microsoft")}}}}}}


class FakeHivex:
    def __init__(self, path):
        self.t = {"SOFTWARE": SOFT, "SYSTEM": SYS, "NTUSER.DAT": USER}[os.path.basename(path).upper()]
        self.n = [("", None), ("root", self.t)]
    def _add(self, name, v): self.n.append((name, v)); return len(self.n) - 1
    def root(self): return 1
    def node_name(self, i): return self.n[i][0]
    def node_children(self, i): return [self._add(k, v) for k, v in self.n[i][1].items() if k != "_v"]
    def node_get_child(self, i, name):
        for k, v in self.n[i][1].items():
            if k.lower() == name.lower() and k != "_v": return self._add(k, v)
    def node_values(self, i): return [self._add(k, v) for k, v in self.n[i][1].get("_v", {}).items()]
    def value_key(self, i): return self.n[i][0]
    def value_value(self, i): return self.n[i][1]


# --- mock GLPI legacy API ----------------------------------------------------
class Mock(http.server.BaseHTTPRequestHandler):
    prefix = "/apirest.php/"
    redirect = ""
    need_app = False
    defaults = {}
    def log_message(self, *a): pass
    def send(self, code, obj, **h):
        b = json.dumps(obj).encode(); self.send_response(code)
        for k, v in h.items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def handle_any(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else None
        s = self.server
        if self.redirect: return self.send(301, {}, Location=self.redirect + self.path)
        if not self.path.startswith(self.prefix):
            self.send_response(404); self.end_headers(); return
        u = urllib.parse.urlsplit(self.path[len(self.prefix):]); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "initSession":
            if self.need_app and self.headers.get("App-Token") != "app":
                return self.send(400, ["ERROR_APP_TOKEN_PARAMETERS_MISSING", "missing"])
            a = self.headers.get("Authorization")
            if not a: return self.send(400, ["ERROR_LOGIN_PARAMETERS_MISSING", "x"])
            if base64.b64decode(a.split()[1]).decode() != "tech:pä:ss": return self.send(401, ["ERROR_GLPI_LOGIN", "bad"])
            return self.send(200, {"session_token": "tok"})
        if self.headers.get("Session-Token") != "tok": return self.send(401, ["ERROR_SESSION_TOKEN_INVALID", ""])
        if u.path == "killSession": s.killed = True; return self.send(200, True)
        if u.path == "getMyEntities": return self.send(200, {"myentities": [{"id": 0, "name": "Root"}, {"id": 3, "name": "HQ"}]})
        if u.path == "changeActiveEntities": return self.send(200, True)
        m = re.fullmatch(r"Software/(\d+)/SoftwareVersion", u.path)
        if m: return self.send(200, [r for r in s.db.get("SoftwareVersion", []) if r["softwares_id"] == int(m[1])])
        if self.command == "GET":
            rows = s.db.get(u.path, [])
            for k, v in q.items():
                f = re.fullmatch(r"searchText\[(\w+)\]", k)
                if f: rows = [r for r in rows if v.lower() in str(r.get(f[1], "")).lower()]
            return self.send(200, rows)
        inp = body["input"]; many = isinstance(inp, list); res = []
        for r in inp if many else [inp]:
            if r.get("name") == "Bad item" or u.path == "Item_DeviceSoundCard":
                res.append({"id": False, "message": "You don&#39;t have permission"}); continue
            s.next += 1
            esc = {k: v.replace("&", "&#38;") if isinstance(v, str) else v for k, v in r.items()}
            s.db.setdefault(u.path, []).append({**self.defaults.get(u.path, {}), **esc, "id": s.next}); res.append({"id": s.next, "message": ""})
        bad = [r for r in res if not r["id"]]
        if bad and len(bad) == len(res): return self.send(400, ["ERROR_GLPI_ADD", res if many else "denied"])
        if bad: return self.send(207, ["ERROR_GLPI_PARTIAL_ADD", res])
        self.send(201, res if many else res[0])
    do_GET = do_POST = handle_any


def serve(tls=None, **attrs):
    h = type("H", (Mock,), attrs)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h); s.db, s.next, s.killed = {}, 100, False
    if tls:
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(tls); s.socket = c.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"127.0.0.1:{s.server_address[1]}"


HW = {"manufacturer": "Dell Inc.", "model": "OptiPlex 7010", "serial": "ABC123", "uuid": "", "chassis": "Laptop",
      "asset_tag": "", "bios": {"vendor": "Dell", "version": "1.2", "date": "03/04/2024"},
      "board": {"vendor": "Dell", "model": "0XYZ", "serial": ""},
      "cpus": [{"name": "Core i5", "vendor": "Intel", "mhz": 4000, "cur_mhz": 3000, "cores": 6, "threads": 12}],
      "memory": [{"mib": 8192, "type": "DDR4", "form": "DIMM", "mhz": 3200, "vendor": "Kingston", "part": "K8", "serial": str(i), "slot": f"D{i}"} for i in (1, 2)],
      "disks": [{"dev": "/dev/sda", "model": "SSD 1", "serial": "S1", "mib": 476940, "bus": "NVME", "kind": "SSD"}],
      "gpus": [{"name": "UHD", "vendor": "Intel", "bus": "0:2", "class": "VGA compatible controller"}],
      "sound": [{"name": "HDA", "vendor": "Intel", "bus": "0:3", "class": "Audio device"}],
      "netcards": [{"name": "I219", "vendor": "Intel", "bus": "0:1f", "class": "Ethernet controller", "mac": "aa:bb"}],
      "controllers": [], "ports": [{"name": "eno1", "mac": "aa:bb", "wifi": False, "bus": "", "ips": ["10.0.0.5"]}]}
PARTS = [{"dev": "/dev/sda3", "disk": "/dev/sda", "fs": "ntfs", "mib": 400000, "label": "OS", "role": "Windows OS", "free_mib": 9, "mount": "/x"}]


def answers(*a):
    it = iter(a); return mock.patch.object(builtins, "input", lambda *_: next(it))


class T(unittest.TestCase):
    def test_keys(self):
        for k, w8 in ((KEY, True), ("NBCDF-GHJKM-PQRTV-WXY23-46789", True), ("BCDFG-HJKMP-QRTVW-XY234-6789B", False)):
            self.assertEqual(w.decode_product_key(encode_key(k, w8)), k)
        self.assertEqual(w.decode_product_key(bytes(164)), "")
        self.assertEqual(w.decode_product_key(b""), "")

    def test_firmware_key(self):
        with tempfile.NamedTemporaryFile() as f:
            f.write(b"MSDM" + bytes(52) + KEY.encode()); f.flush()
            self.assertEqual(w.firmware_key(f.name), KEY)

    def windows(self):
        d = tempfile.mkdtemp()
        cfg = os.path.join(d, "WINDOWS", "system32", "Config"); os.makedirs(cfg)
        for n in ("SOFTWARE", "SYSTEM"): open(os.path.join(cfg, n), "w").close()
        os.makedirs(d + "/Users/bob"); open(d + "/Users/bob/ntuser.dat", "w").close()
        self.assertEqual(w.describe_volume(d), "Windows OS")
        with mock.patch.object(w, "hivex", mock.Mock(Hivex=FakeHivex)): return w.read_windows(d)

    def test_registry(self):
        r = self.windows()
        self.assertEqual((r["hostname"], r["product"], r["build"], r["arch"], r["installed"]),
                         ("ACCT-PC-01", "Microsoft Windows 11 Pro", "10.0.26100.42", "64-bit", "2025-01-01"))
        self.assertEqual([s["name"] for s in r["software"]], ["7-Zip & Tools", "Bad item", "Reader", "Teams"])
        self.assertEqual(r["software"][0]["date"], "2025-01-31")
        self.assertEqual([(k["key"][-5:], k["generic"]) for k in r["keys"]], [("6789B", False), ("3V66T", True)])

    def test_dmidecode_and_size(self):
        r = w.parse_dmidecode("Handle 0x1, DMI type 17, 84 bytes\nMemory Device\n\tSize: 16 GB\n\tFlags:\n\t\tx: y\n\tLocator: A1\n\nHandle 0x2, DMI type 1, 27 bytes\nSystem\n\tSerial Number: Default string\n")
        self.assertEqual(r[0][1]["Locator"], "A1"); self.assertEqual(w.to_mib("16 GB"), 16384)
        self.assertEqual(w.clean(r[1][1]["Serial Number"]), ""); self.assertEqual(w.to_mib("No Module Installed"), 0)

    def test_full_push_twice(self):
        s, addr = serve()
        win = self.windows()
        with answers("http://" + addr, "yes", "tech", "2"), mock.patch.object(w.getpass, "getpass", lambda *_: "pä:ss"):
            g = w.connect()
        self.assertEqual(g.entity, 3)
        self.assertIsNone(w.existing_computer(g, HW))
        cid, prob = w.push(g, win["hostname"], HW, win, KEY, PARTS)
        db = s.db; c = db["Computer"][0]
        self.assertEqual((c["name"], c["serial"], c["entities_id"]), ("ACCT-PC-01", "ABC123", 3))
        self.assertEqual(db["Item_OperatingSystem"][0]["license_number"], KEY)
        self.assertEqual(len(db["Item_DeviceMemory"]), 2); self.assertEqual(len(db["DeviceMemory"]), 1)
        self.assertEqual(db["NetworkPort"][0]["NetworkName__ipaddresses"], {"-1": "10.0.0.5"})
        self.assertEqual(db["DeviceFirmware"][0]["date"], "2024-03-04")
        self.assertEqual(len(db["Item_SoftwareVersion"]), 3)
        self.assertEqual(sorted(p.split(":")[0] for p in prob), ["Audio device", "Software"])
        self.assertEqual(w.existing_computer(g, HW)["id"], cid)
        n = {k: len(v) for k, v in db.items()}
        g.cache.clear(); w.push(g, "SECOND", HW, win, KEY, PARTS)
        for k in ("Software", "SoftwareVersion", "Manufacturer", "DeviceProcessor", "OperatingSystem", "OperatingSystemKernelVersion"):
            self.assertEqual(len(db[k]), n[k], k + " was duplicated")
        self.assertEqual(len(db["Item_SoftwareVersion"]), 6)
        g.logout(); self.assertTrue(s.killed)

    def test_wrong_password_then_app_token(self):
        s, addr = serve(prefix="/glpi/apirest.php/", need_app=True)
        pw = iter(["nope", "pä:ss"])
        with answers("http://" + addr, "yes", "tech", "app", "1", "tech", "app", "1"), mock.patch.object(w.getpass, "getpass", lambda *_: next(pw)):
            g = w.connect()
        self.assertTrue(g.base.endswith("/glpi/apirest.php")); self.assertEqual(g.token, "tok")

    def test_http_refused_and_redirect(self):
        s, addr = serve()
        with answers("no"): self.assertIsNone(w.locate_server("http://" + addr))
        _, front = serve(redirect="http://" + addr)
        with answers("yes"): self.assertEqual(w.locate_server("http://" + front).base, f"http://{addr}/apirest.php")

    def test_self_signed_https(self):
        d = tempfile.mkdtemp()
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=glpi",
                        "-keyout", d + "/k", "-out", d + "/c"], check=True, capture_output=True)
        with open(d + "/p", "w") as f: f.write(open(d + "/k").read() + open(d + "/c").read())
        s, addr = serve(tls=d + "/p")
        with answers("no"): self.assertIsNone(w.locate_server(addr))
        with answers("yes"): g = w.locate_server(addr)
        self.assertEqual(g.base, f"https://{addr}/apirest.php")
        g.login("tech", "pä:ss"); self.assertEqual(g.token, "tok")

    def test_socket_comment(self):
        c = panel.glpi.socket_comment; p = {"socket": "SFP+", "source": "library"}
        new = "Socket type: SFP+ (library)"
        self.assertEqual([c(p), c(p, "Socket type: library"), c(p, "Room 2\r\nSocket type: x\r\nend"), c(p, "Room 2")],
                         [new, new, f"Room 2\n{new}\nend", f"Room 2\n{new}"])
        self.assertEqual(c({**p, "source": ""}), "Socket type: SFP+")

    def test_patch_panel(self):
        s, addr = serve()
        login = ("http://" + addr, "yes", "tech", "2")
        # 1U with bad answers first; then a taken name, another name; then one that is skipped
        with answers("0", "1.5", "1", "x", "24", "3", "2", "", *login, "1",
                     "2", "48", "1", "Patch panel 1U 24-port RJ45 keystone", "Big one", "1",
                     "1", "24", "2", "", "", ""), \
                mock.patch.object(panel.glpi.getpass, "getpass", lambda *_: "pä:ss"), \
                mock.patch.object(Mock, "defaults", {"PassiveDCEquipment": {"is_deleted": 0}}):
            panel.main()
        db = s.db; a, b = db["PassiveDCEquipment"]; m, n = db["PassiveDCEquipmentModel"]
        self.assertEqual((a["is_template"], a["template_name"], a["entities_id"]), (1, m["name"], 3))
        self.assertEqual((m["required_units"], n["required_units"], b["template_name"]), (1, 2, "Big one"))
        self.assertEqual((a["passivedcequipmentmodels_id"], b["passivedcequipmentmodels_id"]), (m["id"], n["id"]))
        self.assertEqual([t["name"] for t in db["PassiveDCEquipmentType"]], ["Patch panel"])
        self.assertNotIn("Glpi\\SocketModel", db)
        mine = [x for x in db["Glpi\\Socket"] if x["items_id"] == a["id"]]
        self.assertEqual((len(mine), len(db["Glpi\\Socket"])), (48, 144))
        self.assertEqual({(x["comment"], "socketmodels_id" in x) for x in mine}, {("Socket type: RJ45 keystone", False)})
        self.assertEqual([(x["name"], x["wiring_side"], x["position"]) for x in mine[:2]],
                         [("Port 01 front", 2, 1), ("Port 01 rear", 1, 1)])
        self.assertTrue(s.killed)

    def test_candidates(self):
        c = w.candidates("fe80::1"); self.assertEqual(c[0][0], "https://[fe80::1]")
        self.assertEqual(w.candidates("http://h/x/apirest.php/")[0], ("http://h", ["/x/apirest.php", "/x/api.php/v1"]))


if __name__ == "__main__":
    unittest.main()
