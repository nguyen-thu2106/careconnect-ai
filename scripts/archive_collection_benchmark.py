"""Recover exact first-run source bytes using documented changes; require every frozen SHA."""
import hashlib,json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
ROOT=Path(__file__).resolve().parents[1];folder=ROOT/'reports/collection_m5.2/validated'
def main():
 manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'));entries={}
 if (folder/'source_snapshot.zip').exists():
  with ZipFile(folder/'source_snapshot.zip') as z:
   for name,digest in manifest['source_sha256'].items():assert hashlib.sha256(z.read(name)).hexdigest()==digest
  print('First benchmark source archive verified.');return
 for name,digest in manifest['source_sha256'].items():
  raw=(ROOT/name).read_bytes()
  if hashlib.sha256(raw).hexdigest()!=digest:
   s=raw.decode('utf-8')
   if name.endswith('/collection_schema.py'):
    s=s.replace("  else:raise ValueError('unclear_duration')\n",'').replace("  else:raise ValueError('unclear_booking_type')\n",'').replace("  else:raise ValueError('unclear_amount')\n",'')
    s=s.replace('dat (?:lich |hen )?truoc','dat truoc')
    s=s.replace("type(p['max_followup_turns']) is not int or not 1<=p['max_followup_turns']<=10", "p['max_followup_turns']!=4").replace(" or not 1<=p['max_drafts']<=16",'')
   elif name.endswith('/collection.py'):
    s=s.replace("  max_followup_turns=state.get('max_followup_turns',4)","  max_followup_turns=4")
    s=s.replace("  if state['version']!=p['version']:raise ValueError('collection_state_version_changed')\n  state.update(policy_sha256=p['sha256'],max_followup_turns=p['max_followup_turns'])", "  if state['policy_sha256']!=p['sha256']:raise ValueError('collection_policy_changed')")
    s=s.replace("   if feedback_spans is not None and not any(w['start']<=u.start and u.end<=w['end'] for w in feedback_spans):\n    meta['rejected_updates'].append(dict(slot=u.slot,reason='outside_feedback_evidence'));continue\n",'')
   raw=s.encode('utf-8')
  assert hashlib.sha256(raw).hexdigest()==digest,name
  entries[name]=raw
 target=folder/'source_snapshot.zip'
 if not target.exists():
  with ZipFile(target,'x',ZIP_DEFLATED) as z:
   for name,raw in entries.items():z.writestr(name,raw)
 with ZipFile(target) as z:
  for name,digest in manifest['source_sha256'].items():assert hashlib.sha256(z.read(name)).hexdigest()==digest
 print('First benchmark source archive verified.')
if __name__=='__main__':main()
