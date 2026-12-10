"""A 1-minute test for the VanaSync themed window: can pywebview (WebView2) make a see-through window on this PC?
Run:  py -m pip install pywebview==6.2.1   then   py dev\\vanasync-shell-test\\see_through_test.py
You should see a brown round "music box" floating on your desktop with NO square window around it."""
import webview

HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;font:16px Segoe UI,sans-serif;overflow:hidden}
.box{position:absolute;inset:30px;border-radius:50%;background:radial-gradient(circle at 40% 35%,#c98a55,#6b3f1f 70%);
     box-shadow:0 10px 30px rgba(0,0,0,.6);display:flex;flex-direction:column;align-items:center;justify-content:center;color:#fff3e0}
.soft{position:absolute;left:0;right:0;bottom:0;height:24px;background:linear-gradient(transparent,rgba(255,0,0,.5))}
.drag{padding:8px 14px;border-radius:8px;background:rgba(0,0,0,.35);cursor:move;margin:6px}
button{font:inherit;margin:6px;padding:6px 14px;border-radius:8px;border:0;background:#fff3e0;color:#5a3418;cursor:pointer}
</style></head><body>
<div class="box"><div class="drag pywebview-drag-region">drag me</div>
<div id="n">clicks on the box: 0</div>
<button onclick="pywebview.api.close()">close</button></div>
<div class="soft"></div>
<script>let n=0;document.querySelector('.box').addEventListener('click',()=>{n++;document.getElementById('n').textContent='clicks on the box: '+n})</script>
</body></html>"""


class Api:
    def close(self):
        webview.windows[0].destroy()


if __name__ == "__main__":
    webview.create_window("VanaSync see-through test", html=HTML, js_api=Api(), width=360, height=360,
                          transparent=True, frameless=True, on_top=True)
    webview.start()
