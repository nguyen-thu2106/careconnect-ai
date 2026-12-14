"""Availability plot from recorded attempts; never plots missing quality as zero."""
import argparse,json
from pathlib import Path
from m74_io import read_consistent as read,write_atomic

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);a=p.parse_args();folder=Path(a.run_dir).resolve()
    protocol=read(folder/'protocol.json');variants=protocol['variants'];planned=sum(protocol['splits'].values())
    rows=[read(path) for path in (folder/'cases').glob('*/*.json')];reviewed=set()
    for path in (folder/'reviews').glob('QA*.json'):
        value=read(path)
        if value['status']=='reviewed':reviewed.update((path.stem,card['variant']) for card in value['reviews'])
    counts={}
    for variant in variants:
        cases=[r for r in rows if r['variant']==variant]
        complete=[r for r in cases if r['status']=='completed'];judged=sum((r['id'],variant) in reviewed for r in complete)
        counts[variant]={'reviewed':judged,'awaiting_review':len(complete)-judged,'pipeline_error':len(cases)-len(complete),'not_attempted':planned-len(cases)}
        assert all(v>=0 for v in counts[variant].values()) and sum(counts[variant].values())==planned
    write_atomic(folder/'coverage_counts.json',{'unit':'scheduled QA/architecture; counts are availability, not quality scores','planned_per_variant':planned,'variants':counts})
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(10,4.6),layout='constrained');left=[0]*len(variants)
    for key,label,color in [('reviewed','Reviewed output','#2563eb'),('awaiting_review','Output awaiting valid review','#38bdf8'),('pipeline_error','Pipeline error','#f59e0b'),('not_attempted','Not attempted','#e2e8f0')]:
        values=[counts[v][key] for v in variants];ax.barh(variants,values,left=left,label=label,color=color,height=.6)
        for i,(start,width) in enumerate(zip(left,values)):
            if width>=8:ax.text(start+width/2,i,str(width),ha='center',va='center',fontsize=9,color='white' if key=='reviewed' else '#0f172a')
        left=[x+y for x,y in zip(left,values)]
    ax.set_xlim(0,planned);ax.invert_yaxis();ax.set_xlabel('Scheduled QA cases per architecture (300 each)')
    ax.set_title(f'M7.4 {folder.name}: measurement and review coverage\nMissing quality judgments remain unknown',loc='left',fontsize=12)
    ax.spines[['top','right','left']].set_visible(False);ax.tick_params(axis='y',length=0);ax.grid(axis='x',alpha=.15);ax.set_axisbelow(True)
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.18),ncol=2,frameon=False,fontsize=9)
    fig.savefig(folder/'coverage.png',dpi=160);plt.close(fig);print(json.dumps(counts))
if __name__=='__main__':main()
