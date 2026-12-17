"""Run with Playwright and Chromium installed. Uses synthetic inputs."""
import tempfile, shutil, os, sys, time, subprocess, urllib.request, json, traceback
from pathlib import Path
from playwright.sync_api import sync_playwright



def verify(browser, slug, root):
    base="http://127.0.0.1:8090"
    env=dict(os.environ,PYTHONUTF8="1",PYTHONUNBUFFERED="1",SUITE_DATA=str(root/"data"),DATABASE_URL="sqlite:///"+(root/"test.db").as_posix(),SUITE_ENV="",ANTHROPIC_API_KEY="")
    log=root/"server.log"
    with log.open("w") as out:
        proc=subprocess.Popen([sys.executable,"run.py"],cwd=root,stdout=out,stderr=out,env=env)
    try:
        for i in range(100):
            if proc.poll() is not None: raise RuntimeError("launch failed")
            try:
                urllib.request.urlopen(base,timeout=1).close()
                break
            except Exception:time.sleep(.12)
        page=browser.new_page(viewport={"width":1160,"height":740})
        page.set_default_timeout(5000)
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
        assert page.goto(base).ok
        page.locator("h1").first.wait_for()
        def api(path,body=None):
            data=None if body is None else json.dumps(body).encode()
            return page.request.fetch(base+path,method="POST" if data else "GET",data=data,headers={"Content-Type":"application/json"})
        assert api("/api/plots").status==401
        token=log.read_text().split("Local reviewer key: ")[1].split()[0]
        page.fill("#secret",token)
        page.click("#unlock button")
        page.wait_for_selector("#unlock",state="hidden")
        shape={"type":"Polygon","coordinates":[[[23.7,38],[23.708,38],[23.708,38.006],[23.7,38]]]}
        r=api("/api/plots",{"name":"Sample parcel","geojson":shape})
        assert r.ok,r.text()
        assert len(api("/api/plots").json())==1
        page.evaluate("map.setView([38.003,23.704],15,{animate:false});load()")
        page.wait_for_selector("[data-del]")
        page.wait_for_timeout(450)
        page.evaluate("window.scrollTo(0,0)")
        page.set_viewport_size({"width":390,"height":844})
        page.wait_for_timeout(300)
        print("WIDTH",slug,page.evaluate("document.documentElement.scrollWidth"))
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        assert not errors,errors
        print("PASS",slug)
        page.close()
    except Exception:
        print("FAIL",slug)
        traceback.print_exc()
        print("\n".join(x for x in log.read_text().splitlines() if "reviewer key" not in x)[-1100:])
        return False
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        log.unlink(missing_ok=True)
    return True

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp) / "app"
    shutil.copytree(Path(__file__).parent,root,ignore=shutil.ignore_patterns(".git",".env","data",".venv","venv","__pycache__"))
    browser = pw.chromium.launch()
    assert verify(browser,"plot-watch",root)
    browser.close()
