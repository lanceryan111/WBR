"""Run from the repo root. Count tracked text in explicit deployment-only paths."""
import json, subprocess, sys
from pathlib import Path

def git(*args):
    return subprocess.check_output(['git', *args])

if git('rev-parse','--show-prefix').strip():
    sys.exit('Run from repo root')
tracked = {Path(s.decode()) for s in git('ls-files','-z').split(b'\0') if s}
if len(sys.argv)==1:
    print(*sorted(tracked), sep='\n')
    sys.exit()
for service, sides in json.loads(Path(sys.argv[1]).read_text()).items():
    for side, roots in sides.items():
        files=set()
        for root in roots:
            p=Path(root)
            matches={f for f in tracked if f==p or p in f.parents}
            if not matches:
                sys.exit(f'No tracked match for {root}')
            files.update(matches)
        if not files:
            print(service,side,'Unknown')
            continue
        lines=0
        for f in sorted(files):
            if f.is_symlink() or not f.is_file():
                sys.exit(f'Check missing file, link or submodule {f}')
            data=f.read_bytes()
            if b'\0' in data:
                sys.exit(f'Exclude binary {f}')
            n=len(data.decode('utf8').splitlines())
            print(service,side,f,n)
            lines+=n
        print('TOTAL',service,side,'files',len(files),'lines',lines,'j2',sum(f.suffix=='.j2' for f in files))
