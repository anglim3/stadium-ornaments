import zipfile,re
PARTS=['Base','Rim','FieldFence','Infield','Logo','StadiumName','VisitDate']
def merge(src,dst):
    z=zipfile.ZipFile(src); x=z.read('3D/3dmodel.model').decode()
    groups={p:([],[]) for p in PARTS}
    for name,body in re.findall(r'<object id="\d+" type="model" name="([^"]+)"[^>]*>(.*?)</object>',x,re.S):
        p=re.sub(r' \(\d+\)$','',name); V,T=groups[p]; base=len(V)
        V+=re.findall(r'<vertex [^>]*/>',body)
        for a,b,c in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"',body): T.append(f'<triangle v1="{int(a)+base}" v2="{int(b)+base}" v3="{int(c)+base}"/>')
    missing=[p for p in PARTS if not groups[p][1]]
    if missing: raise SystemExit(f'export is missing parts: {missing}')
    res=''.join(f'<object id="{i}" type="model" name="{p}"><mesh><vertices>{"".join(groups[p][0])}</vertices><triangles>{"".join(groups[p][1])}</triangles></mesh></object>\n' for i,p in enumerate(PARTS,2))
    # one assembly, so the slicer keeps the parts stacked and lets each take its own filament
    res+='<object id="1" type="model" name="Ornament"><components>'+''.join(f'<component objectid="{i}"/>' for i in range(2,2+len(PARTS)))+'</components></object>\n'
    head=x[:x.index('<resources>')]
    out=head+'<resources>\n'+res+'</resources>\n<build><item objectid="1"/></build>\n</model>\n'
    with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as o:
        for n in z.namelist(): o.writestr(n,out if n=='3D/3dmodel.model' else z.read(n))
