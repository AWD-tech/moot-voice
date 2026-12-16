#!/usr/bin/env python3
"""Generate an offline, searchable HTML guide and matching UTF-8 CSV."""
import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from sequences import catalog


PAGE = r"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Moot · Voice commands</title>
<style>
:root{color-scheme:light dark;--bg:#f6f6f3;--fg:#1b1b1c;--sub:#535356;--border:#d0d0cf;--paper:white}
@media(prefers-color-scheme:dark){:root{--bg:#161618;--fg:#fafafa;--sub:#bdbcbe;--border:#454549;--paper:#232326}}
*{box-sizing:border-box}
body{margin:auto;background:var(--bg);color:var(--fg);font:1.0625rem/1.5 system-ui,sans-serif;max-width:65rem;padding:3rem 5vw}
h1{font-size:clamp(2rem,6vw,3.4rem);margin:0;line-height:1.1;letter-spacing:-.045em}
p{max-width:67ch}small{display:block;color:var(--sub);font-weight:500}
section,nav{display:flex;flex-wrap:wrap;gap:.75rem;align-items:center}
label{font-weight:600;flex:1 1 15rem;min-width:0}
input,select,button{font:inherit;padding:.65rem .8rem;border-radius:.7rem;background:var(--paper);color:var(--fg);border:1px solid var(--border)}
input,select{display:block;width:100%;margin-top:.3rem;font-weight:400}
button:enabled{cursor:pointer}button:disabled{opacity:.5}
:focus-visible{outline:3px solid #4086e7;outline-offset:3px}
nav{margin:1.25rem 0}#count{margin-right:auto}
ul{margin:0;padding:0;list-style:none}
li{display:grid;grid-template-columns:13rem 1fr;padding:1rem .25rem;border-top:1px solid var(--border)}
b{font-variant-numeric:tabular-nums}
@media(max-width:43rem){body{padding-top:1.5rem}li{display:block}#count{width:100%}}
</style>
<main>
<h1>Moot voice commands</h1>
<p>Say the steps, or say <b>“Run sequence 1”</b>. Check the proposed actions. Say <b>“Confirm”</b> to run them or <b>“Cancel”</b> to discard them. Say <b>“Stop”</b> to halt a running sequence.</p>
<p>Use apps with an open window. Menus, selections and scroll areas must be available. Copy replaces the clipboard. Hide affects all windows of an app. These combinations were tested on a simulated desktop.</p>
<section aria-label="Filter commands">
<label>Search by app, action or number<input type="search" id="search" placeholder="Try Preview zoom, or 295"></label>
<label>Task<select id="task"><option value="">All tasks</option></select></label>
</section>
<nav aria-label="Results"><span role="status" id="count"></span>
<button id="prev">Previous</button><button id="next">Next</button></nav>
<ul id="rows" aria-label="Matching commands"></ul>
</main>
<script>
const data = __COMMANDS__;
const get = id => document.getElementById(id);
const task = get("task"), search = get("search"), size = 40;
for (const name of [...new Set(data.map(row=>row[0]))].sort()) task.add(new Option(name,name));
let offset = 0;
function render(reset=false) {
  if (reset) offset=0;
  const terms=search.value.trim().toLowerCase().replace(/^run sequence /,"").split(/\s+/);
  const hits=[];
  data.forEach(([name,command],i)=>{
    if (task.value && name!==task.value) return;
    const text=(name+" "+command).toLowerCase();
    if (terms.every(t => /^\d+$/.test(t) ? Number(t)===i+1 : text.includes(t))) hits.push(i);
  });
  const end=Math.min(offset+size,hits.length);
  get("prev").disabled=offset===0;
  get("next").disabled=end>=hits.length;
  get("count").textContent=hits.length ? (offset+1)+"–"+end+" of "+hits.length.toLocaleString()+" commands" : "No matches. Try another app or task.";
  get("rows").replaceChildren(...hits.slice(offset,end).map(i=>{
    const [name,command]=data[i], li=document.createElement("li"), b=document.createElement("b");
    b.textContent="Run sequence "+(i+1);
    const text=document.createElement("span");
    text.textContent=command;
    const tag=document.createElement("small");
    tag.textContent=name;
    text.append(tag);li.append(b,text);return li;
  }));
}
get("prev").onclick=()=>{offset-=size;render()};
get("next").onclick=()=>{offset+=size;render()};
search.oninput=task.onchange=()=>render(true);
render();
</script></html>"""


def export(folder):
    folder.mkdir(parents=True, exist_ok=True)
    rows = catalog()
    raw = json.dumps(rows, ensure_ascii=True, separators=(',', ':')).replace('<', r'\u003c')
    (folder / 'Moot-sequences.html').write_text(PAGE.replace('__COMMANDS__', raw), encoding='utf-8')
    with (folder / 'Moot-sequences.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['Number', 'Voice shortcut', 'Task', 'Spoken steps'])
        for number, (category, command) in enumerate(rows, 1):
            writer.writerow([number, f'Run sequence {number}', category, command])
    print(f'Exported {len(rows):,} sequences to {folder}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?', default=Path('.build'))
    export(parser.parse_args().folder)
