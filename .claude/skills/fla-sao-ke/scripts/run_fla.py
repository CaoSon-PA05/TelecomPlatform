#!/usr/bin/env python3
"""
run_fla.py - Chạy module FLA (Financial Ledger Analyzer) của Sentinel Platform
trên 1..N file sao kê Excel và xuất báo cáo Excel.

Cách hoạt động: mở app thật (Khoi_chay_du_an.html) trong Edge/Chrome headless,
nạp file vào ô #fla-file-input (đúng đường đi của người dùng), đợi pipeline
bank-parser -> NLP -> graph -> fraud -> calibration chạy xong, rồi gọi
exportFlaXlsx() và hứng file tải về. KHÔNG sửa bất kỳ file nào của dự án.

Zero-server-leak: dữ liệu chỉ đi qua http://127.0.0.1 (máy cục bộ) + trình
duyệt headless cục bộ. Chỉ thư viện JS (SheetJS/JSZip/d3) được tải từ CDN.

Dùng:
  python run_fla.py <file1.xlsx> [file2.xlsx ...] [-o THU_MUC_RA] [--with-report]
                    [--project DIR] [--timeout 300]
Kết quả cuối cùng in ra stdout dạng JSON (một khối), log tiến trình ra stderr.
Cần: Python 3.9+, `pip install websocket-client`, Microsoft Edge hoặc Chrome.
"""
import argparse, functools, http.server, json, os, shutil, socket, subprocess
import sys, tempfile, threading, time, urllib.request, zipfile, re
import xml.etree.ElementTree as ET

try:
    import websocket  # websocket-client
except ImportError:
    sys.exit("Thiếu thư viện: chạy  python -m pip install websocket-client")

ENTRY = "Khoi_chay_du_an.html"
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, max_size=None, timeout=60)
        self.i = 0
        self.events = []

    def call(self, method, params=None, timeout=60):
        self.i += 1
        mid = self.i
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            try:
                msg = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
        raise TimeoutError(method)

    def eval(self, expr, await_promise=False, timeout=60):
        r = self.call("Runtime.evaluate", {
            "expression": expr, "returnByValue": True, "awaitPromise": await_promise}, timeout=timeout)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "JS error"))
        return r["result"].get("value")


def xlsx_overview(path):
    """Tên sheet + số dòng dữ liệu (không cần openpyxl)."""
    out = []
    with zipfile.ZipFile(path) as z:
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
              "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rmap = {r.get("Id"): r.get("Target") for r in rels}
        for sh in wb.find("m:sheets", ns):
            rid = sh.get("{%s}id" % ns["r"])
            target = rmap[rid].lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            xml = z.read(target).decode("utf8", "ignore")
            out.append({"sheet": sh.get("name"), "rows": len(re.findall(r"<row[ >]", xml))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--with-report", action="store_true",
                    help="xuất thêm báo cáo điều tra (FLA_BaoCaoDieuTra_*.xlsx)")
    ap.add_argument("--project", default=None)
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    project = os.path.abspath(a.project or os.path.join(here, "..", "..", "..", ".."))
    if not os.path.isfile(os.path.join(project, ENTRY)):
        sys.exit(f"Không thấy {ENTRY} trong {project} (dùng --project)")
    files = [os.path.abspath(f) for f in a.files]
    for f in files:
        if not os.path.isfile(f):
            sys.exit(f"Không thấy file: {f}")
        if not re.search(r"\.xlsx?$", f, re.I):
            sys.exit(f"Chỉ nhận .xlsx/.xls: {f}")
    out_dir = os.path.abspath(a.out or os.path.join(os.path.dirname(files[0]), "FLA_KetQua"))
    os.makedirs(out_dir, exist_ok=True)
    dl_dir = tempfile.mkdtemp(prefix="fla_dl_")

    browser = next((b for b in BROWSERS if os.path.isfile(b)), None)
    if not browser:
        sys.exit("Không tìm thấy Microsoft Edge/Chrome.")

    # 1. http server cục bộ (chỉ 127.0.0.1) phục vụ thư mục dự án
    hport = free_port()
    handler = functools.partial(QuietHandler, directory=project)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", hport), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    # 2. trình duyệt headless
    dport = free_port()
    prof = tempfile.mkdtemp(prefix="fla_prof_")
    proc = subprocess.Popen([
        browser, "--headless=new", f"--remote-debugging-port={dport}",
        f"--user-data-dir={prof}", "--no-first-run", "--disable-gpu",
        "--no-default-browser-check", "--remote-allow-origins=*",
        "--js-flags=--max-old-space-size=8192",  # file lớn: nâng trần heap V8 để tab không hết bộ nhớ
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    result = {"ok": False}
    T0 = time.time()
    try:
        ws_url = None
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{dport}/json", timeout=2))
                pg = [t for t in tabs if t.get("type") == "page"]
                if pg:
                    ws_url = pg[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.5)
        if not ws_url:
            sys.exit("Không kết nối được trình duyệt headless.")
        c = CDP(ws_url)
        for m in ("Page.enable", "Runtime.enable", "DOM.enable", "Inspector.enable"):
            c.call(m)
        c.call("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": dl_dir})

        log("• Mở app Sentinel (FLA)...")
        c.call("Page.navigate", {"url": f"http://127.0.0.1:{hport}/{ENTRY}"})
        for _ in range(120):
            if c.eval("typeof flaProcessFiles==='function' && typeof BankParser!=='undefined' "
                      "&& typeof XLSX!=='undefined' && document.readyState==='complete'"):
                break
            time.sleep(0.5)
        else:
            sys.exit("App không tải xong (kiểm tra kết nối Internet cho thư viện CDN: SheetJS/JSZip/d3).")

        log(f"• Nạp {len(files)} file sao kê...")
        root = c.call("DOM.getDocument", {"depth": 1})["root"]["nodeId"]
        nid = c.call("DOM.querySelector", {"nodeId": root, "selector": "#fla-file-input"})["nodeId"]
        c.call("DOM.setFileInputFiles", {"nodeId": nid, "files": files})

        log("• Chạy pipeline (parse → NLP → graph → fraud → calibration)...")
        end = time.time() + a.timeout
        ready = False
        while time.time() < end:
            try:  # pipeline JS đồng bộ có thể làm trang treo lâu -> chờ tiếp
                st = c.eval("({n:(_flaState&&_flaState.data?_flaState.data.length:0),"
                            "s:(document.getElementById('fla-pipeline-status')||{}).textContent||''})",
                            timeout=max(60, a.timeout))
            except TimeoutError:
                break
            if st["n"] > 0 and st["s"].startswith("✓ Hoàn tất"):
                ready = True
                break
            if st["s"].startswith("⚠ Không đọc") or st["s"].startswith("✗"):
                break
            time.sleep(1)
        status = c.eval("(document.getElementById('fla-pipeline-status')||{}).textContent||''", timeout=a.timeout)
        files_info = c.eval("JSON.stringify(_flaUploadedFiles||[])", timeout=a.timeout)
        files_info = json.loads(files_info)
        result["pipeline_status"] = status
        result["input_files"] = [{k: f.get(k) for k in ("name", "bankName", "txCount", "error")} for f in files_info]
        if not ready:
            result["error"] = "Pipeline không hoàn tất: " + (status or "hết thời gian chờ")
            raise SystemExit

        result["summary"] = json.loads(c.eval("""JSON.stringify((function(){
          const d=_flaState.data, acc={}, banks={};
          d.forEach(t=>{acc[t.accountNumber]=(acc[t.accountNumber]||0)+1; banks[t.bankName||t.bank||'?']=1;});
          const sc=_flaAccountScores||{}, lv={};
          Object.values(sc).forEach(s=>{lv[s.riskLevel]=(lv[s.riskLevel]||0)+1;});
          const top=Object.entries(sc).map(([k,v])=>({account:k,score:v.score,level:v.riskLevel}))
            .sort((x,y)=>(y.score||0)-(x.score||0)).slice(0,10);
          return {transactions:d.length, accounts:Object.keys(acc).length, txPerAccount:acc,
                  banks:Object.keys(banks), riskLevels:lv, topRisk:top,
                  graph:_flaGraphResult&&_flaGraphResult.stats||null};})())"""))

        before = set(os.listdir(dl_dir))
        log("• Xuất Excel...")
        c.eval("exportFlaXlsx()", timeout=a.timeout)
        if a.with_report:
            time.sleep(2)
            c.eval("flaExportInvestigation()", timeout=a.timeout)
        want_report = 1 if a.with_report else 0
        t_end = time.time() + 120
        got = []
        while time.time() < t_end:
            time.sleep(1)
            new = [f for f in os.listdir(dl_dir) if f not in before and not f.endswith(".crdownload")]
            main_files = [f for f in new if not f.startswith("FLA_BaoCaoDieuTra")]
            rep = [f for f in new if f.startswith("FLA_BaoCaoDieuTra")]
            if main_files and len(rep) >= want_report:
                time.sleep(1)
                got = new
                break
        if not got:
            result["error"] = "Không nhận được file xuất (xem toast lỗi của app)."
            raise SystemExit

        outputs = []
        for f in got:
            src = os.path.join(dl_dir, f)
            if f.lower().endswith(".zip"):
                with zipfile.ZipFile(src) as z:
                    for n in z.namelist():
                        z.extract(n, out_dir)
                        outputs.append(os.path.join(out_dir, n))
            else:
                dst = os.path.join(out_dir, f)
                shutil.move(src, dst)
                outputs.append(dst)
        result["outputs"] = [{"file": o, "sheets": xlsx_overview(o)} for o in outputs if o.lower().endswith(".xlsx")]
        errs = [e for e in c.events if e.get("method") == "Runtime.exceptionThrown"]
        result["js_exceptions"] = len(errs)
        result["ok"] = True
    except SystemExit:
        pass
    except Exception as e:  # noqa
        result["error"] = f"{type(e).__name__}: {e}"
        try:
            result["browser_exit_code"] = proc.poll()  # None = còn sống; khác None = trình duyệt đã sập
            result["cdp_events"] = [e.get("method") for e in c.events if e.get("method", "").startswith(("Inspector.", "Target."))][-5:]
            result["elapsed_s"] = round(time.time() - T0)
        except Exception:
            pass
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        httpd.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
        shutil.rmtree(dl_dir, ignore_errors=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
