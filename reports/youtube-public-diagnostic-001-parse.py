"""Offline parse of the saved response using the exact frozen adapter source."""
import hashlib,json,subprocess,sys,types
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
source=subprocess.check_output(['git','show','bac4620:research_service/youtube_public.py'],cwd=BASE.parent)
module=types.ModuleType('research_service._diagnostic_frozen_youtube')
module.__package__='research_service'
exec(compile(source,'bac4620:research_service/youtube_public.py','exec'),module.__dict__)
body=(BASE/'youtube-public-diagnostic-001-response.txt').read_bytes()
docs=module.parse_search(body.decode('utf-8',errors='replace'),'industrial visual inspection',20)
result={'frozen_commit':'bac462006c067d647c85884cbe259733e71e4932','frozen_module_sha256':hashlib.sha256(source).hexdigest(),
        'response_sha256':hashlib.sha256(body).hexdigest(),'offline_frozen_parser':'passed','document_count':len(docs),
        'samples':[{k:d.get(k) for k in ('original_id','title','author','published_at','duration_seconds','read_depth','raw')} for d in docs[:3]],
        'new_network_calls':0,'root060_reproduced':False,'root060_cause':'unknown: original failing response was not preserved in the supplied task record'}
(BASE/'youtube-public-diagnostic-001-parse-evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=True,indent=2))
