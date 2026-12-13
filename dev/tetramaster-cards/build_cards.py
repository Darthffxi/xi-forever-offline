"""250 new Tetra Master cards (ids 251-500) from SeraphisXI's MoogleTactics catalogue.
One card per distinct LOOK: pictures that pixelize to nearly the same sprite (goblins in different gear,
skeletons, demons...) are merged. Stats are fitted to the existing 250 cards tier by tier."""
import re,csv,collections,sys,os
import numpy as np, cv2
from PIL import Image
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from pixelize import pixelize
cards_lua,src_csv,art_dir,back_png,out_dir=sys.argv[1:6]
TOTAL=250
tm=[]
for line in open(cards_lua,encoding='utf-8'):
    m=re.match(r'\s*\[(\d+)\] = \{ "((?:[^"\\]|\\.)*)", "([0-9A-F])([PMXA])([0-9A-F])([0-9A-F])" \}',line)
    if m: tm.append(dict(name=m.group(2),atk=int(m.group(3),16),type=m.group(4),pd=int(m.group(5),16),md=int(m.group(6),16)))
BON={'X':2,'A':4}; TIERS=['Common','Uncommon','Rare','Epic','Legendary']
def tier(s): return 1 if s<=5 else 2 if s<=10 else 3 if s<=16 else 4 if s<=22 else 5
for c in tm: c['s']=c['atk']+c['pd']+c['md']+BON.get(c['type'],0); c['tier']=tier(c['s'])
N=len(tm); tcount=collections.Counter(c['tier'] for c in tm); prof={}
for t in range(1,6):
    cs=[c for c in tm if c['tier']==t]; tot=sum(c['atk']+c['pd']+c['md'] for c in cs) or 1
    prof[t]=dict(strengths=sorted(c['s'] for c in cs),a=sum(c['atk'] for c in cs)/tot,p=sum(c['pd'] for c in cs)/tot,m=sum(c['md'] for c in cs)/tot,types=collections.Counter(c['type'] for c in cs))
tmnames=set(c['name'].lower() for c in tm)
SUF=re.compile(r'[ _](war|mnk|whm|blm|rdm|thf|pld|drk|bst|brd|rng|sam|nin|drg|smn|blu|cor|pup|MC|NI|NP|fished|club|sword|axe|staff)$')
def clean(n):
    n=re.sub(r'\s*\[[^\]]*\]','',n)
    while SUF.search(n): n=SUF.sub('',n)
    return n.strip()
def family_word(v):
    if len(v)<4: return None
    c=collections.Counter()
    for r in v:
        w=r['clean'].split()
        if len(w)>=2:
            c[w[-1]]+=1
            if w[0]!=w[-1]: c[w[0]]+=1
    if not c: return None
    word,cnt=c.most_common(1)[0]
    return word if cnt/len(v)>=0.4 and len(word)>=3 and word[0].isupper() else None
rows=list(csv.DictReader(open(src_csv,encoding='utf-8')))
for r in rows:
    for k in ('stars','up','right','down','left','level_from','level_to'): r[k]=int(r[k])
    r['sum']=r['up']+r['right']+r['down']+r['left']; r['clean']=clean(r['name']); r['messy']=r['clean']!=r['name']
by=collections.defaultdict(list)
for r in rows:
    if r['portrait_model'] not in ('','0'): by[r['portrait_model']].append(r)
pics=[]
for model,v in by.items():
    img=pixelize(os.path.join(art_dir,'m%s.png'%model))
    if img is None: continue
    a=np.array(img); small=cv2.resize(a,(14,17),interpolation=cv2.INTER_AREA).astype(np.float32)
    pics.append(dict(model=model,models=[model],own=list(v),members=list(v),img=img,mask=a[...,3]>0,small=small,minlvl=min(r['level_from'] for r in v)))
def same_look(p,q):
    inter=(p['mask']&q['mask']).sum(); union=(p['mask']|q['mask']).sum()
    if union==0 or inter/union<0.80: return False
    both=(p['small'][...,3]>100)&(q['small'][...,3]>100)
    if both.sum()<10: return False
    return float(np.abs(p['small'][...,:3]-q['small'][...,:3])[both].mean())<28
def boss(p):
    v=p['members']; return len(v)==1 and v[0]['stars']>=4 and p['minlvl']<=90
top_need=round(TOTAL*(tcount[4]+tcount[5])/N)
looks=[]; merged=0
for p in sorted(pics,key=lambda p:(-len(p['own']),p['minlvl'],p['own'][0]['name'])):
    for q in looks:
        if same_look(p,q):
            q['members']+=p['own']; q['models'].append(p['model']); merged+=1; break
    else: looks.append(p)
def boss(p): return len(p['members'])==1 and p['own'][0]['stars']>=4 and p['minlvl']<=90
bosses=sorted([p for p in looks if boss(p)],key=lambda p:(-p['own'][0]['stars'],-p['own'][0]['sum'],p['own'][0]['name']))[:top_need]
commons=[p for p in looks if not boss(p) and p['minlvl']<=75]
commons.sort(key=lambda p:(-len(p['members']),p['minlvl'],p['own'][0]['name']))
accepted=bosses+commons; nb=len(bosses)
print('pictures',len(pics),'different looks',len(looks),'merged',merged,'bosses',nb,'candidates',len(accepted))
RENAME={'Jackpot':'Magic Pot','Kedgebelly Kate':'Morbol','Two of Coins':'Cardian','Eraser':'Doll','Orcish Stonelauncher':'Orcish Warmachine',
 'Kumbaba':'Treant','Oil Slick':'Slime',
 'Yagudos Elemental':'Air Elemental','Kaneakeluh':'Cockatrice','Strongarm Zodvad':'Jotunn','Kulili':'Dahak','Bendigeit Vran':'Fomor',
 'Cyranuce M Cutauleon':'Drake','Giollemitte B Feroun':'Elvaan Knight','Addled Tumor':'Doomed','Goblins Leech':'Canal Leech','Ruebezahl':'Golem',
 'Satyral':'Manticore','Pyracmon':'Seeker','Tsaagan':'Raptor','Elel':'Corse','Ulphuabo':'Phuabo','Ulyovra':'Yovra','Eozdei':'Zdei','Temenos Aern':'Aern',
 'Apollyon Cyhiraeth':'Cyhiraeth','Gerwitzs Sword':'Ancient Weapon','Aerns Xzomit':'Xzomit','Aht Urhgan Attercop':'Attercop','Locus Wivre':'Wivre',
 'Alexander Image':'Alexander','Khimaira 13':'Khimaira','Thunder Gremlin':'Gremlin','Lightning Gremlin':'Gremlin','Poltergeist':'Evil Weapon','Weapon':'Evil Weapon',
 'Kamlanaut':"Kam'lanaut",'Ealdnarche':"Eald'narche",'Skeleton Warrior':'Skeleton Warrior','Calf':'Calf','Skull':'Skeleton Warrior','Avatar':None,
 'Gere':None,'Ealdnarche 2':None,'Doppelganger Dio':None,'Draugar2':None,'Bahamut':None}
TAG=re.compile(r' (?:RP|OHR|GM|WW|HI|DoR|SoZT|NM|BC|X)$')
def tidy(n):
    if not n.startswith('Ark Angel'):
        while TAG.search(n): n=TAG.sub('',n)
    return n.strip()
import json
MATCH=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'server_match.json'))) if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)),'server_match.json')) else {}
SPECIES_NAME={'yellow_bee':'Bee','hill_lizard':'Lizard','opo_opo':'Opo-opo','flock_bat':'Bats','magic_pot':'Magic Pot','sea_monk':'Sea Monk','evil_weapon':'Evil Weapon',
 'orcish_warmachine':'Orcish Warmachine','blue_sahagin':'Sahagin','yellow_sahagin':'Lake Sahagin','green_poroggo':'Poroggo','red_yztarg':'Yztarg','triple_gear':'Gears',
 'black_wyrm':'Wyrm','golden_mantid':'Mantid','earth_elemental':'Earth Elemental','blue_wyvern':'Wyvern','antica':'Antican','kindred':'Demon','gorger':'Gorger',
 'corpselight':'Corpselight','spheroid':'Spheroid','pixie':'Pixie','roc':'Roc','hydra':'Hydra','vampyr':'Vampyr','snoll':'Snoll','doomed':'Doomed','soulflayer':'Soulflayer',
 'hpemde':'Hpemde','korrigan':'Korrigan','dahak':'Dahak','bird':'Bird','ghost':'Ghost','hound':'Hound'}
FINAL={'Mourioche':'Tiny Mandragora','Dynamis Yagudo':'Yagudo','Goblin S':'Goblin Reaper','Warrior':'Mamool Ja','Mamool Ja Diver':'Pond Sahagin',
 'Dynamis Quadav':'Dark Quadav','Assassin Fly Large':'Assassin Fly','Ark Angels Behemoth':None,'Ark Angels Adamantoise':'Adamantoise','Gola Tlugvi':'Elder Treant',
 'Sturdy Pyxis':'Pyxis','Dread Dealing Dredodak':'Goblin Hangman','Temenos Moblin':'Moblin','Temenos Cryptonberry':'Cryptonberry','Decontaminator':'Millstone',
 'Guimauve':'Custard','Disassembler':'Chariot','Warchief':'Orcish Overlord','Draugars Wyvern':'Lesser Wyvern','Wyvern':'Drake','Elvaan Knight':'Fomor Knight',
 'Marchelute':'Shade','Greater Pugil':'Pugil','Brutal Sheep':'Sheep','Thread Leech':'Leech','Apex Jagil':'Jagil','Bark Tarantula':'Tarantula','Sadfly':'Gadfly',
 'Antican Triarius':'Antican','Gigas Martialist':'Gigas','ZaDha Adamantking':"Za'Dha Adamantking",'Gerwitzs Scythe':"Gerwitz's Scythe"}
PEOPLE={'humes','elvaan','tarutaru','mithra','galks'}
KEEP_PEOPLE=re.compile(r"^(Tenzen|Zeid|Ark Angel|Kamlanaut|Ealdnarche|Trion|Makki-Chebukki|Shantotto|Ajido-Marujido|Maat|Shadow of Rage|Prishe)")
TAIL=re.compile(r"[ _](fished|past|Small|CP|D|AC|AS|CM|CL|BD|CN|RFS|SoZ|ENS|FY|jungle|\d+|\[[^\]]*\])$")
def pretty(n):
    n=n.replace('_',' ')
    for _ in range(6):
        n2=tidy(clean(TAIL.sub('',n)))
        if n2==n: break
        n=n2
    return n.strip()
def badname(n): return bool(re.search(r"\b[A-Z] [A-Z]|DAurphe|dOraguille|Vanguards |Goblins |^Bravo|NV\d",n))
info={}
for p in accepted:
    mt=MATCH.get('m%s.png'%p['model'])
    info[p['model']]=mt
spcount=collections.Counter(mt['species'][0][0] for mt in info.values() if mt and mt['species'])
used=set(tmnames); sel=[]; dropped=[]; bones=0
for p in sorted(accepted,key=lambda p:-len(p['members'])):
    v=p['own']; mt=info.get(p['model'])
    rep=min(v,key=lambda r:(r['messy'],r['stars'],r['level_from'],r['sum'],len(r['name']),r['name']))
    topm=max(p['members'],key=lambda r:(r['stars'],r['sum']))
    base=tidy(rep['clean']); f=family_word(p['members'])
    sp=mt['species'][0][0] if mt and mt['species'] else None
    if (base in RENAME and RENAME[base] is None) or re.search(r'Prime$|Avatar$',base): dropped.append(base); continue
    if sp in PEOPLE and not KEEP_PEOPLE.match(base): dropped.append(base+' (person)'); continue
    single=len(p['members'])==1
    cands=[]
    if single or KEEP_PEOPLE.match(base): cands=[RENAME.get(base),base]
    else:
        if base in RENAME: cands.append(RENAME[base])
        if sp and sp not in ('unclassified',) and spcount[sp]==1: cands.append(SPECIES_NAME.get(sp,sp.replace('_',' ').title()))
        if mt:
            for n,c in mt['top']:
                pn=pretty(n)
                if c<20 and not badname(pn) and len(pn)>2: cands.append(pn)
        if f and f in RENAME and RENAME[f]: cands.append(RENAME[f])
        cands+=[f,base]
    cands=[c for c in cands if c]
    if re.search(r'Skull|Skeleton|Draugar|Bones',base+' '+' '.join(cands[:1])):
        cands=[c for c in ['Skeleton Warrior','Draugar','Skull of Gluttony'] if c in cands or c==base or (c=='Skeleton Warrior' and sp=='skeleton')][:1]
    name=next((c for c in cands if c.lower() not in used),None)
    if name is None: dropped.append(base); continue
    if name in FINAL:
        if FINAL[name] is None: dropped.append(base); continue
        if FINAL[name].lower() not in used: name=FINAL[name]
    used.add(name.lower())
    sel.append(dict(rep,cardname=name,group=len(p['members']),strongest=tidy(topm['clean']),img=p['img'],model=p['model'],models=p['models'],mnames=sorted({r['name'] for r in p['members']}),species=sp or '',nms=(mt or {}).get('nms',0),servermobs=(mt or {}).get('mobs',0)))
sel=sorted(sel,key=lambda r:0)[:]
bs=[x for x in sel if x['group']==1 and x['stars']>=4]; cs=[x for x in sel if not (x['group']==1 and x['stars']>=4)]
cs.sort(key=lambda x:-x['group']); sel=bs+cs[:max(0,TOTAL-len(bs))]
print('dropped (already a card, an avatar, a twin):',len(dropped),dropped)
sel.sort(key=lambda r:(r['stars'],r['sum'],r['level_from'],r['cardname']))
n=len(sel); out=[]; start=0; acc=0
for t in range(1,6):
    acc+=tcount[t]; end=round(n*acc/N); grp=sel[start:end]; start=end; p=prof[t]; k=len(grp)
    if k==0: continue
    tt=sum(p['types'].values()); nA=round(k*p['types'].get('A',0)/tt); nX=round(k*p['types'].get('X',0)/tt); nM=round(k*p['types'].get('M',0)/tt)
    for i,r in enumerate(grp): r['_s']=p['strengths'][min(len(p['strengths'])-1,int((i+0.5)/k*len(p['strengths'])))]
    order=sorted(range(k),key=lambda i:-grp[i]['_s']); types=[None]*k
    for i in order[:nA]: types[i]='A'
    for i in order[nA:nA+nX]: types[i]='X'
    rest=sorted([i for i in range(k) if types[i] is None],key=lambda i:-(grp[i]['left']+grp[i]['up']-grp[i]['down']-grp[i]['right']))
    for j,i in enumerate(rest): types[i]='M' if j<nM else 'P'
    for i,r in enumerate(grp):
        ty=types[i]; body=max(0,r['_s']-BON.get(ty,0)); den=(r['up']+r['right'])/2+r['down']+r['left']
        w=[0.5*p['a']+0.5*((r['up']+r['right'])/2)/den,0.5*p['p']+0.5*r['down']/den,0.5*p['m']+0.5*r['left']/den]
        ws=sum(w); ideal=[body*x/ws for x in w]; vals=[min(15,int(x)) for x in ideal]; rem=body-sum(vals)
        fr=sorted(range(3),key=lambda j:-(ideal[j]-int(ideal[j]))); j=0
        while rem>0 and j<30:
            idx=fr[j%3]
            if vals[idx]<15: vals[idx]+=1; rem-=1
            j+=1
        out.append(dict(name=r['cardname'],tier=TIERS[t-1],code='%X%s%X%X'%(vals[0],ty,vals[1],vals[2]),attack=vals[0],type=ty,pdef=vals[1],mdef=vals[2],strength=sum(vals)+BON.get(ty,0),
            element=r['element'],mt_stars=r['stars'],mt_numbers='%d/%d/%d/%d'%(r['up'],r['right'],r['down'],r['left']),level_from=r['level_from'],expansion=r['expansion'],
            monsters_with_this_look=r['group'],stats_taken_from=r['name'],strongest_with_this_look=r['strongest'],source_portrait='m%s.png'%r['model'],species=r['species'],server_monsters=r['servermobs'],server_notorious=r['nms'],models=' '.join(r['models']),member_names='|'.join(r['mnames']),_img=r['img']))
os.makedirs(os.path.join(out_dir,'Cards'),exist_ok=True)
back=Image.open(back_png).convert('RGBA').crop((18,822,60,873)); S=3; COLS=25; pad=4; cw,ch=42*S,51*S
sheet=Image.new('RGBA',(COLS*(cw+pad)+pad,((len(out)+COLS-1)//COLS)*(ch+pad)+pad),(30,30,36,255))
for i,o in enumerate(out):
    o['new_id']=251+i; img=o.pop('_img'); img.save(os.path.join(out_dir,'Cards','%03d.png'%o['new_id']))
    t=back.copy(); t.alpha_composite(img); sheet.alpha_composite(t.resize((cw,ch),Image.NEAREST),(pad+(i%COLS)*(cw+pad),pad+(i//COLS)*(ch+pad)))
sheet.convert('RGB').save(os.path.join(out_dir,'new_cards_251-500_sheet.png'))
cols=['new_id']+[c for c in out[0].keys() if c!='new_id']
with open(os.path.join(out_dir,'tetra_master_new_cards_251-500.csv'),'w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(out)
print('written',len(out),dict(collections.Counter(o['tier'] for o in out)),dict(collections.Counter(o['type'] for o in out)),dict(collections.Counter(o['expansion'] for o in out)))
print('tier mismatches',sum(1 for o in out if TIERS[tier(o['strength'])-1]!=o['tier']),'monsters covered',sum(o['monsters_with_this_look'] for o in out))
for t in TIERS: print(t,[o['name'] for o in out if o['tier']==t][:14])
