"""Local voice utilities and opt-in, single-use calls to trusted stdio MCP tools."""
import ast
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import json
import math
import operator
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_CONFIG = Path.home()/'Library/Application Support/MootVoice/tools.json'
_DRAFTS = Path.home()/'Moot Drafts'


@dataclass
class ToolRequest:
    label: str = field(repr=False)
    _run: Callable[[], Awaitable[str]] = field(repr=False)
    _used: bool = field(default=False, init=False, repr=False)

    async def execute(self) -> str:
        if self._used:
            return 'Already requested.'
        self._used = True
        try:
            async with asyncio.timeout(20):
                return await self._run()
        except Exception:
            # Never forward stderr, paths, SDK errors or tool arguments.
            return 'Tool failed. Check the result before trying again.'


_OPS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.Div:operator.truediv}
_NUMBERS = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split()


def _calculate(text):
    expression = re.sub(r"^(?:what is|what's|calculate|compute) ", '', text)
    for word, symbol in (('plus','+'),('minus','-'),('times','*'),('multiplied by','*'),('divided by','/')):
        expression = re.sub(r'\b'+word+r'\b',symbol,expression)
    if len(expression)>120 or not re.fullmatch(r'[0-9. ()+*/×÷-]+',expression):
        return
    if not re.search(r'\d',expression) or not re.search(r'[+*/×÷-]',expression):
        return

    def value(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            return float(node.value)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            return (-1 if isinstance(node.op,ast.USub) else 1)*value(node.operand)
        if isinstance(node,ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](value(node.left),value(node.right))
        raise ValueError

    try:
        result=value(ast.parse(expression.replace('×','*').replace('÷','/'),mode='eval').body)
        if math.isfinite(result):
            return f'{result:.12g}'
    except ZeroDivisionError:
        return 'Cannot divide by zero.'
    except (SyntaxError, ValueError, OverflowError):
        pass
    return 'Try addition, subtraction, multiplication or division.'


_UNITS = {}
for _group, _items in {
    'length': [(1,'m meter meters metre metres'),(1000,'km kilometer kilometers kilometre kilometres'),
               (.01,'cm centimeter centimeters centimetre centimetres'),(.001,'mm millimeter millimeters millimetre millimetres'),
               (.0254,'in inch inches'),(.3048,'ft foot feet'),(1609.344,'mi mile miles'),(.9144,'yd yard yards')],
    'weight': [(1,'kg kilogram kilograms kilos'),(.001,'g gram grams'),(.45359237,'lb lbs pound pounds'),
               (.028349523125,'oz ounce ounces')],
    'time': [(1,'s second seconds'),(60,'min minute minutes'),(3600,'h hour hours'),(86400,'day days')],
    'volume': [(1,'l liter liters litre litres'),(.001,'ml milliliter milliliters millilitre millilitres')],
    'temperature': [(1,'c celsius'),(5/9,'f fahrenheit')]
}.items():
    for _scale, _names in _items:
        for _name in _names.split():
            _UNITS[_name]=(_group,_scale,32 if _name in ('f','fahrenheit') else 0)


def _convert(text):
    m=re.fullmatch(r"(?:convert |what is |what's )?(-?\d{1,12}(?:\.\d+)?) *(?:°|degrees? )?([a-z]+) (?:in|to) (?:°|degrees? )?([a-z]+)",text)
    if not m or m[2] not in _UNITS or m[3] not in _UNITS:
        return
    group, scale, offset = _UNITS[m[2]]
    other, multiplier, shift = _UNITS[m[3]]
    if group!=other:
        return 'Those units measure different things.'
    value=(float(m[1])-offset)*scale/multiplier+shift
    return f'{value:.8g} {m[3]}'


_CITIES = {name.rsplit('/',1)[-1].replace('_',' ').lower():name for name in (
    'UTC','America/Toronto','America/Vancouver','America/New_York','America/Chicago',
    'America/Los_Angeles','America/Denver','America/Mexico_City','America/Sao_Paulo',
    'Europe/London','Europe/Dublin','Europe/Madrid','Europe/Paris','Europe/Berlin',
    'Europe/Rome','Africa/Cairo','Africa/Lagos','Africa/Nairobi','Europe/Amsterdam',
    'Asia/Tokyo','Asia/Shanghai','Asia/Seoul','Asia/Singapore','Asia/Kolkata',
    'Asia/Dubai','Australia/Sydney','Pacific/Auckland')}
_CITIES.update({'san francisco':'America/Los_Angeles','new york city':'America/New_York',
                'mumbai':'Asia/Kolkata','delhi':'Asia/Kolkata','ottawa':'America/Toronto'})


def _clock(text):
    m=re.fullmatch(r"(what time is it|what day is it|what(?: is|'s) (?:the |today's )?(?:time|date)|time|date)(?: today)?(?: in ([a-z ]+))?",text)
    if not m:
        return
    if m[2] and m[2] not in _CITIES:
        return
    try:
        now=datetime.now(ZoneInfo(_CITIES[m[2]]) if m[2] else None)
    except ZoneInfoNotFoundError:
        return
    return now.strftime('%I:%M %p').lstrip('0') if 'time' in m[1] else now.strftime('%A, %B %-d, %Y')


async def _draft(body):
    _DRAFTS.mkdir(mode=0o700,exist_ok=True)
    if _DRAFTS.is_symlink() or _DRAFTS.stat().st_uid!=os.getuid():
        return 'Check the Moot Drafts folder.'
    # Exclusive creation and a generated name keep dictation out of file paths.
    with tempfile.NamedTemporaryFile(mode='w+',encoding='utf-8',dir=_DRAFTS,delete=False,
                                     prefix='Draft-',suffix='.txt') as f:
        f.write(body+'\n')
        f.flush()
        f.seek(0)
        if f.read()!=body+'\n':return 'I couldn’t verify the saved draft.'
    return 'Saved in Moot Drafts.'


def _tools():
    try:
        with os.fdopen(os.open(_CONFIG,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022:
                return {}
            data=f.read(65537)
        if len(data)>65536:
            return {}
        entries=json.loads(data)
        if not isinstance(entries,dict):
            return {}
    except (OSError,ValueError,RecursionError):
        return {}
    allowed={}
    for alias, spec in entries.items():
        if not re.fullmatch(r'[a-z][a-z0-9 -]{0,47}',alias) or not isinstance(spec,dict):
            continue
        if set(spec)-{'command','args','tool','input','result'} or spec.get('result','status') not in ('status','number'):
            continue
        executable=spec.get('command')
        args=spec.get('args',[])
        if not (isinstance(executable,str) and os.path.isabs(executable) and '\0' not in executable
                and os.path.isfile(executable) and os.access(executable,os.X_OK)
                and isinstance(args,list) and all(isinstance(a,str) and '\0' not in a for a in args)
                and all(isinstance(k,str) and re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9.-]{0,99}',k)
                        for k in [spec.get('tool'),spec.get('input','text')])):
            continue
        allowed[alias]=spec
    return allowed


def _identity(spec):
    """Pin the executable and explicit script arguments across the review."""
    try:
        files=[Path(spec['command'])]
        for arg in spec.get('args',[]):
            if arg and not arg.startswith('-') and '://' not in arg:
                candidate=_CONFIG.parent/arg
                if candidate.is_file():files.append(candidate)
        result=[]
        for path in files:
            info=path.stat()
            if (not stat.S_ISREG(info.st_mode) or info.st_mode&0o022 or
                    info.st_uid not in (0,os.getuid())):return None
            result.append((info.st_dev,info.st_ino,info.st_size,info.st_ctime_ns))
        return tuple(result)
    except (OSError,ValueError):
        return None


async def _call(alias,spec,value,identity):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if _tools().get(alias)!=spec or _identity(spec)!=identity:
        return 'Tool settings changed. Ask again.'
    # The server and process arguments always come from the local allowlist.
    params=StdioServerParameters(command=spec['command'],args=spec.get('args',[]),cwd=_CONFIG.parent)
    arguments={spec['input']:value} if 'input' in spec else {}
    with open(os.devnull,'w') as log:
        async with stdio_client(params,errlog=log) as (reader,writer):
            async with ClientSession(reader,writer) as client:
                await client.initialize()
                result=await client.call_tool(spec['tool'],arguments)
    if result.isError:
        return 'Tool reported an error.'
    # Only opt-in, short numbers are spoken. No free-form server text goes
    # to the voice synthesizer or chat provider.
    if spec.get('result')=='number':
        number=getattr(result.content[0],'text','').strip() if len(result.content)==1 else ''
        if re.fullmatch(r'-?[0-9]{1,9}(?:\.[0-9]{1,8})?',number):
            return number
        return 'The tool returned no usable number.'
    return 'Tool returned. I couldn’t independently verify the result.'


async def propose(text:str) -> ToolRequest | str | None:
    """Parse the user's own words. Only read-only utilities answer before review."""
    if not text or len(text)>2000:
        return
    text=text.strip()
    words=' '.join(text.rstrip(' .?!').lower().replace('’',"'").split())
    if words in ('list tools','list my tools','what tools are available','show tools'):
        names=list(await asyncio.to_thread(_tools))
        return 'Calculator, conversions, clock, drafts'+(', '+', '.join(names[:10]) if names else '')+'.'
    if re.match(r'^(?:use|run) (?:the )?tool\b',words):
        m=re.fullmatch(r'(?:use|run) (?:the )?tool (.+?)(?: with (.+))?',text.rstrip('.!?'),re.I)
        if not m:
            return 'Name a configured tool.'
        alias=m[1].lower()
        spec=(await asyncio.to_thread(_tools)).get(alias)
        if spec is None:
            return 'Unknown tool. Say list tools.'
        if bool(m[2])!=('input' in spec) or (m[2] and (len(m[2])>500 or not m[2].isprintable())):
            return 'Check the input for that tool.'
        identity=await asyncio.to_thread(_identity,spec)
        if not identity:return 'Check tool file ownership and permissions.'
        # Assistant.offer speaks the first line only. Keep the exact private
        # input visible for review without reading it aloud or embedding in repr.
        label=f'Run {alias} ({spec["tool"]}). This tool may share data or change files'
        if m[2]:label+='\nInput — '+m[2]
        return ToolRequest(label,lambda:_call(alias,spec,m[2],identity))
    draft=re.fullmatch(r'(?:save|create|write) (?:a |my )?(?:text )?draft (?:saying|that says|with text) (.+)',text,re.I)
    if draft and draft[1].isprintable():
        return ToolRequest('Save a local draft in Moot Drafts\n'+draft[1],lambda:_draft(draft[1]))
    if re.match(r'^(?:save|create|write) (?:a |my )?(?:text )?draft\b',words):
        return 'Dictate a single line for the draft.'
    result=_clock(words)
    if result:
        return result
    numeric=' '.join(str(_NUMBERS.index(w)) if w in _NUMBERS else w for w in words.split())
    return _convert(numeric) or _calculate(numeric)
