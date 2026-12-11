"""Always-on diagnostics; never an acceptance result and never replaces R14/R15 gates."""
import json
from pathlib import Path
root=Path('results'); out=Path('r15-diagnostic.json'); rows=[]
for api in (26,34):
 p=root/f'device-{api}'/'r15'
 rows.append({'api':api,'path':str(p),'present':p.is_dir(),'batch':json.loads((p/'batch-status.json').read_text()) if (p/'batch-status.json').is_file() else None,'files':sorted(str(x.relative_to(p)) for x in p.rglob('*') if x.is_file()) if p.is_dir() else []})
out.write_text(json.dumps({'scope':'diagnostic-only','lanes':rows},indent=2)+'\n'); print(out.read_text())
