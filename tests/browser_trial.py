"""Opt-in real Chrome test using a new temporary profile and two local views."""
import tempfile
import subprocess
import time
import threading
from pathlib import Path
from unittest.mock import patch

import quick
import effects
from screen_reader import Reader
from composer_trial import until


def trial():
    chrome=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    assert chrome.is_file() and quick.ready(False)
    ws=quick.kit.NSWorkspace.sharedWorkspace()
    previous=ws.frontmostApplication()
    with tempfile.TemporaryDirectory(prefix='moot-web-') as folder:
        page=Path(folder)/'moot.html'
        page.write_text("""<!doctype html><meta charset=utf-8><title>Moot browser test</title>
        <body style="padding:48px;font:28px sans-serif">
        <h1>Amber Notebook</h1>
        <label><input type=checkbox style="width:30px;height:30px" aria-label="Lilac Toggle"
         onchange="document.querySelector('h1').textContent=this.checked?'Mint Notebook':'Amber Notebook'"> Lilac Toggle</label>
        <p><textarea aria-label="Blue Memo" style="width:360px;height:120px;font:24px sans-serif">Cloud</textarea>
        <script>setInterval(()=>{const v=document.querySelector('textarea').value;
        if (v.includes('Mist')) document.querySelector('h1').textContent='Result '+v},100)</script>
        <p><a href="next.html">Open sample page</a>""")
        (page.parent/'next.html').write_text('<title>Moot next view</title><h1>Copper Garden</h1>')
        front=quick.front
        p=subprocess.Popen([chrome,'--user-data-dir='+str(Path(folder)/'sandbox'),'--no-first-run',
            '--disable-background-networking','--no-default-browser-check','--disable-sync',
            '--force-renderer-accessibility','--window-position=60,140','--window-size=670,610',
            '--app='+page.as_uri()],stderr=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        try:
            until(lambda:front()==p.pid,'Temporary Chrome session did not receive focus',12)
            # Bind all lookups to our new process. Any other app interrupts.
            def only_trial():
                return p.pid if p.poll() is None and front()==p.pid else -1
            with patch.object(quick,'front',only_trial):
                app=quick.ax.AXUIElementCreateApplication(p.pid)
                quick.ax.AXUIElementSetMessagingTimeout(app,.3)
                stop=threading.Event()
                win=until(lambda:quick.attr(app,'FocusedWindow'),'No test window')
                reader=Reader()
                def summary():
                    return reader.handle('summary')['answer']
                def contains(text):
                    return text in summary()
                until(lambda:contains('Amber Notebook'),'Initial page not recognized',12)
                print('Real Chrome page visible: Amber Notebook',flush=True)
                check=until(lambda:quick.find(win,'lilac toggle',stop),'No unique visible test switch')
                assert len(check)==1
                element=check[0][0]
                assert int(quick.attr(element,'Value'))==0
                result=quick.perform('Click Lilac Toggle',stop)
                print('Browser checkbox:',result,flush=True)
                assert result=='Control change verified.' and int(quick.attr(element,'Value'))==1
                until(lambda:contains('Mint Notebook'),'Updated page not observed')
                print('Changed heading verified: Mint Notebook',flush=True)
                field=until(lambda:quick.find(win,'blue memo',stop),'No test editor')
                assert len(field)==1
                element=field[0][0]
                assert quick.attr(element,'Value')=='Cloud'
                result=quick.perform('Click Blue Memo',stop)
                print('Browser field focus:',result,flush=True)
                assert quick.attr(app,'FocusedUIElement')==element
                bounds=effects.selection(quick,element)
                assert bounds is not None
                start,size=bounds
                expected='Cloud'[:start]+'Mist'+'Cloud'[start+size:]
                def editable(key):
                    return quick.ax.AXUIElementIsAttributeSettable(element,'AX'+key,None)
                print('Text control',quick.attr(element,'Role'), quick.attr(element,'DOMIdentifier'),
                      'Selection',bounds,'Expected',expected,'value setter',editable('Value'),
                      'selection setter',editable('SelectedText'),flush=True)
                ready=quick.perform('Type Mist',stop,'remember')
                assert isinstance(ready,dict),ready
                result=quick.perform('Type Mist',stop,'reviewed')
                value=quick.attr(element,'Value')
                print('Browser edit:',result,'Actual',repr(value),'Selection',effects.selection(quick,element),flush=True)
                assert result=='Text verified.' and value==expected
                assert effects.selection(quick,element)==(start+4,0)
                until(lambda:contains('Result '+expected),'DOM and AX disagree')
                assert quick.perform('',stop,'text_state')=='The text still matches.'
        finally:
            restore=front()==p.pid
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=8)
            time.sleep(.45)  # Allow Chrome's profile writers to exit before temporary cleanup.
            if restore and previous and not previous.isTerminated():
                previous.activateWithOptions_(quick.kit.NSApplicationActivateIgnoringOtherApps)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Enable assertions')
    trial()
