from PIL import Image
from pathlib import Path

def confirm(d,g):
    # This diagnostic must never search around for a successful tap or silently shift it.
    x,y,r,b=g['post'];k=min((r-x)/900,(b-y)/600);assert k>0,'empty board';pt=(round((x+r)/2+80*k),round((y+b)/2-140*k));assert tuple(g['pre'])==tuple(g['post']) and tuple(g['original'])==pt,'board moved; do not tap';colors=[]
    for stage in ('under','over','armed'):
        with Image.open(d/('edge-'+stage+'.png')) as f:colors.append(f.convert('RGB').getpixel(pt))
    assert colors==[(251,250,244),(224,191,182),(224,191,182)],f'edge not confirmed at {pt}: {colors}'
    return pt
