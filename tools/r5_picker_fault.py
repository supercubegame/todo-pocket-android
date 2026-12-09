"""A read-only observer for one synthetic API26 Files-stop window. Never acceptance.

Retain argv, lengths and hashes, and only attributable Java class/frame names.
Never retain unrelated log text, clear buffers, restart Files or issue UI input.
"""
import hashlib
import os
import re
import subprocess
import tempfile
import time

import r5_photo_contract as c

ARGV = ('adb', '-s', 'emulator-5554', 'logcat', '-b', 'crash', '-d',
        '-t', '160', '-v', 'epoch', 'AndroidRuntime:E', '*:S')
BUDGET = 3
BYTE_LIMIT = 1024 * 1024
SCOPE = 'API26_SYNTHETIC_FILES_DIALOG_DIAGNOSTIC_ONLY'
ROW = re.compile(rb'\s*(\d{10}\.\d{1,9})\s+([1-9]\d*)\s+([1-9]\d*)\s+E\s+AndroidRuntime\s*:\s?(.*)')
CLASS = r'(?:java|javax|android|androidx|com\.android|com\.google\.android)(?:\.[A-Za-z_$][\w$]*)+'
KIND = re.compile(r'(?:Caused by:\s*)?(' + CLASS + r')(?::.*)?')
FRAME = re.compile(r'at (' + CLASS + r')\(([A-Za-z_$][\w$]*\.java:\d{1,6}|Native Method|Unknown Source)\)')


def sample():
    start = time.monotonic()
    meta = dict(argv=list(ARGV), budget_seconds=BUDGET, attempts=1, exit=None, timed_out=False)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            p = subprocess.run(ARGV, stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=BUDGET)
            meta['exit'] = p.returncode
        except subprocess.TimeoutExpired:
            meta['timed_out'] = True
        except OSError as exc:
            meta['error_type'] = type(exc).__name__
        meta['seconds'] = round(time.monotonic() - start, 4)
        for name, stream in [('stdout', out), ('stderr', err)]:
            meta[name + '_bytes'] = stream.tell()
            if stream.tell() <= BYTE_LIMIT:
                stream.seek(0)
                meta[name + '_sha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
        ok = (meta['exit'] == 0 and not meta['timed_out'] and not meta['stderr_bytes']
              and meta['stdout_bytes'] <= BYTE_LIMIT)
        meta['status'] = 'observed' if ok else 'unavailable'
        out.seek(0)
        return meta, out.read() if ok else None


def field(which, owner=None):
    """One small Android-8-compatible read. Never infer a PID or clock from missing output."""
    if which == 'pid' and owner in c.DOCS:
        tail, pattern = ('pidof', owner), rb'[1-9][0-9]{0,6}\n?'
    elif which == 'epoch' and owner is None:
        tail, pattern = ('date', '+%s'), rb'[0-9]{10}\n?'
    else:
        raise ValueError('unknown diagnostic field')
    argv = ARGV[:3]+('shell','-n','-T')+tail
    rec = dict(argv=list(argv), budget_seconds=2, attempts=1, exit=None, timed_out=False, value=None)
    start = time.monotonic(); out = err = b''
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=2)
        out, err, rec['exit'] = p.stdout, p.stderr, p.returncode
        if not err and p.returncode == 0 and re.fullmatch(pattern,out):
            rec['value'] = out.strip().decode('ascii')
    except subprocess.TimeoutExpired as exc:
        out, err = exc.stdout or b'', exc.stderr or b''; rec['timed_out'] = True
    except OSError as exc:
        rec['error_type'] = type(exc).__name__
    rec.update(seconds=round(time.monotonic()-start,4),stdout_bytes=len(out),stderr_bytes=len(err),
               stdout_sha256=c.digest(out),stderr_sha256=c.digest(err));return rec


def stopped_frame(root):
    if root is None:
        return False
    tops = root.findall('node')
    if len(tops) != 1 or tops[0].get('package') != 'android':
        return False
    owner = {'android'}
    try:
        panel = c.one(tops[0], owner, **{'resource-id': 'android:id/parentPanel'})
        header = c.one(panel, owner, **{'resource-id': 'android:id/topPanel'})
        title = c.one(header, owner, **{'resource-id': 'android:id/alertTitle',
                      'class': 'android.widget.TextView', 'text': 'Files has stopped'})
        restart = c.one(panel, owner, **{'resource-id': 'android:id/aerr_restart',
                        'class': 'android.widget.Button', 'clickable': 'true'})
        return c.contains(panel, restart) and c.contains(header, title)
    except (AssertionError, ValueError):
        return False


def arm(d):
    # Called after this lane attested the synthetic emulator. Bind again to the exact run.
    env = os.environ
    if (d.api != 26 or d.stage != 'picker-slip' or tuple(d.a) != ARGV[:3]
            or (env.get('GITHUB_ACTIONS'), env.get('GITHUB_REPOSITORY'),
                env.get('GITHUB_JOB'), env.get('TEST_API')) !=
               ('true', 'supercubegame/todo-pocket-android', 'device', '26')):
        return None
    scope = c.load(d.f / 'scope.json')
    ident = scope['identity']
    if (scope['api'] != 26 or scope['package'] != c.APP or scope['receiver'] != c.TEST
            or scope['manifest'] != env.get('MANIFEST') or d.t != scope['nonce']
            or c.token({'identity': ident}, scope['manifest'], 26) != d.t
            or (ident['sha'], ident['run'], ident['attempt']) !=
               tuple(env.get(k) for k in ('CANDIDATE', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))):
        return None
    previous = c.readxml(d.f, 'retired-picker').findall('node')
    if len(previous) != 1 or previous[0].get('package') not in c.DOCS:
        return None
    owner = previous[0].get('package'); meta, raw = sample()
    return {'binding': scope, 'owner': owner, 'before': meta, 'before_raw': raw,
            'pre_tap_pid': field('pid',owner), 'tap_command': None, 'post_tap_clock': None}


def mark_tapped(d):
    # Sample AFTER the original successful tap, not on the host clock. Whole seconds are
    # all API26 toybox promises. A stack in that same second remains a candidate only.
    arm = getattr(d,'picker_fault_window',None)
    if arm is not None:
        arm['tap_command'] = d.seq
        arm['post_tap_clock'] = field('epoch')


def events(raw):
    rows = []
    for line in raw.splitlines():
        if not line.strip() or re.fullmatch(rb'-+ (?:beginning of|switch to) crash', line):
            continue
        if not ROW.fullmatch(line):
            raise ValueError('unsupported crash buffer format')
        rows.append(line)
    return rows


def compare(before, after, owner):
    if owner not in c.DOCS or before is None or after is None:
        return {'observation': 'unavailable'}
    try:
        old, new = events(before), events(after)
        if new[:len(old)] != old:
            return {'observation': 'buffer_changed_without_provable_prefix'}
        if len(new) >= 160:  # At the tail limit, earlier rows in this window may be missing.
            return {'observation': 'window_may_be_truncated'}
        threads = {}
        for row in new[len(old):]:
            ts, pid, tid, msg = ROW.fullmatch(row).groups()
            threads.setdefault((pid.decode(), tid.decode()), []).append((ts.decode(), msg.decode('utf-8')))
    except (ValueError, UnicodeError):
        return {'observation': 'unreadable_buffer'}
    blocks = []
    for (pid, tid), lines in threads.items():
        starts = [i for i, (_, text) in enumerate(lines) if text.startswith('FATAL EXCEPTION:')]
        for i, end in zip(starts, starts[1:] + [len(lines)]):
            body = [text.strip() for _, text in lines[i+1:end]]
            headers = [text for text in body if text.startswith('Process: ')]
            if not body or headers != ['Process: ' + owner + ', PID: ' + pid] or body[0] != headers[0]:
                continue
            kinds, frames = [], []
            for line in body[1:]:
                typ, loc = KIND.fullmatch(line), FRAME.fullmatch(line)
                if typ:
                    kinds.append(typ[1])
                elif loc and kinds:
                    frames.append(loc[1]+'('+loc[2]+')')
            blocks.append(dict(epoch=lines[i][0], pid=pid, tid=tid, process=owner,
                               exception_types=kinds[:4], frames=frames[:16], frame_count=len(frames)))
    if len(blocks) != 1:
        return {'observation': 'no_unique_new_owned_java_fatal', 'matching_blocks': len(blocks)}
    if not blocks[0]['exception_types'] or not blocks[0]['frames']:
        return {'observation': 'owned_header_without_usable_stack'}
    return {'observation': 'same_package_candidate_only', 'candidate': blocks[0]}


def attribute(result, pre_pid, tap_clock, end_clock):
    """Never claim the tap CAUSED a crash. Only name a known-PID stack inside the clock bracket."""
    if result.get('observation') != 'same_package_candidate_only':
        return result
    from decimal import Decimal
    candidate = result['candidate']; out = dict(result, causal_link='not established')
    def value(probe):
        if not isinstance(probe,dict) or probe.get('attempts')!=1 or probe.get('exit')!=0 or probe.get('timed_out') is not False or probe.get('stderr_bytes')!=0:
            return None
        return probe.get('value')
    pid, lo, hi = map(value,(pre_pid,tap_clock,end_clock))
    if not pid or pid != candidate['pid']:
        return dict(out, binding='missing_or_different_pre_tap_picker_pid')
    if not lo or not hi or not all(re.fullmatch(r'[0-9]{10}',v) for v in (lo,hi)):
        return dict(out, binding='device_clock_not_bound')
    # 30 s picker wait + one outstanding 20 s UI dump + bounded side probes. A clock
    # jump, timestamp in the ambiguous tap second, or future timestamp cannot be attributed.
    if not (0 <= int(hi)-int(lo) <= 60 and Decimal(lo)+1 <= Decimal(candidate['epoch']) <= Decimal(hi)):
        return dict(out, binding='outside_provable_device_clock_window')
    return dict(observation='known_picker_pid_java_stack_after_tap', causal_link='not established',
                binding='unique same-process header and conservative device-clock window', stack=candidate)


def finish(d, error):
    armed = getattr(d, 'picker_fault_window', None)
    if (d.stage != 'picker-slip' or d.api != 26 or str(error) != 'system document picker did not open'
            or not armed or not stopped_frame(d.last)):
        return
    if type(armed.get('tap_command')) is not int:
        return
    meta = c.load(d.f/'commands'/f"{armed['tap_command']:04d}.json")
    if (meta['stage'] != 'picker-slip' or meta['exit'] != 0 or meta['attempts'] != 1
            or len(meta['argv']) != 10 or tuple(meta['argv'][:8]) != ARGV[:3]+('shell','-n','-T','input','tap')
            or not all(v.isdecimal() for v in meta['argv'][8:]) or d.seq <= armed['tap_command']):
        return
    after, raw = sample(); end_clock=field('epoch')
    finding=attribute(compare(armed['before_raw'],raw,armed['owner']),armed['pre_tap_pid'],armed['post_tap_clock'],end_clock)
    report = dict(scope=SCOPE, run_scope=armed['binding'], owner=armed['owner'],
                  pre_tap_pid=armed['pre_tap_pid'],post_tap_clock=armed['post_tap_clock'],end_clock=end_clock,
                  tap_command=armed['tap_command'], last_ui_command=d.seq,
                  ui_sha256=c.digest((d.f/'last-observed.xml').read_bytes()),
                  primary_sha256=c.digest((d.f/'first-failure.json').read_bytes()),
                  before=armed['before'], after=after, **finding)
    c.put(d.f/'picker-fault.json', report)
