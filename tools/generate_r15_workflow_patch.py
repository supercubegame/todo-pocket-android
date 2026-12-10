#!/usr/bin/env python3
"""Generate, never hand-author, the R15 workflow unified diff.

Usage:
  python3 tools/generate_r15_workflow_patch.py BASELINE_R14.yml OUTPUT.patch

BASELINE_R14.yml must be the exact file from fixed R14
1983c1796a2facc5142ee0194fb63c01d2e425f4. The script applies only structural
string edits and emits difflib's unified diff; it never touches GitHub or runs
Actions. The candidate patch is generated with context n=3 so `git apply --check` validates hunks against the complete clone.
"""
from __future__ import annotations
import difflib, pathlib, sys

def mutate(lines):
    text=''.join(lines)
    if text.count('\n  build:\n') != 1 or text.count('\n  device:\n') != 1:
        raise ValueError('baseline must contain one build and one device job')
    text=text.replace('\n  build:\n', '\n  build:\n    # R15 admission is a host gate; do not build before host plan succeeds.\n    needs: host\n', 1)
    text=text.replace('\n  device:\n    needs: build\n', '\n  device:\n    needs: [host, build]\n', 1)
    marker='''    env:\n      TEST_API: ${{ matrix.api }}\n      MANIFEST: ${{ needs.build.outputs.manifest }}\n'''
    if text.count(marker) != 1: raise ValueError('device env marker is not unique')
    text=text.replace(marker, marker+'      R5_MODE: ${{ needs.host.outputs.control_mode }}\n', 1)
    return text.splitlines(keepends=True)

def main():
    if len(sys.argv)!=3: raise SystemExit('usage: generate_r15_workflow_patch.py BASELINE OUTPUT')
    src=pathlib.Path(sys.argv[1]); out=pathlib.Path(sys.argv[2]); old=src.read_text().splitlines(keepends=True); new=mutate(old)
    patch=''.join(difflib.unified_diff(old,new,fromfile='a/.github/workflows/r5-ci.yml',tofile='b/.github/workflows/r5-ci.yml',n=3))
    if not patch: raise ValueError('no workflow change generated')
    out.write_text(patch)

if __name__=='__main__': main()
