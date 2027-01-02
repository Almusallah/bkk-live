#!/usr/bin/env python3
"""Build a compact unified catalog from observed scanner records. No network or invented rows."""
import argparse,base64,datetime as dt,hashlib,io,json,re,subprocess,sys
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
from hcmc_rental_rules import assess
ROOT=Path(__file__).resolve().parents[1]
def canonical(link):
 u=urlsplit(link)
 if u.scheme not in ('https','http') or not u.hostname or u.username:return None
 host=u.hostname.lower().removeprefix('www.')
 if re.search(r'(^|\.)fazwaz\.(com|co\.th|vn)$',host):
  m=re.search(r'-u(\d+)(?:/|$)',u.path)
  if m:return 'fazwaz:'+m.group(1)
 q=urlencode(sorted((k,v) for k,v in parse_qsl(u.query) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid')))
 return urlunsplit(('https',host,u.path.rstrip('/'),q,''))
PHONE=re.compile(r'(?<![A-Za-z\d/.-])(?:\+?84|\+?66|0)[ .-]?\d{1,3}(?:[ .-]?\d{3}){2}\d?(?!\d)')
def scrub(rows):
 """Advertisers put phone numbers in titles; the public app does not repeat them."""
 for r in rows:
  for k in ('title','notes','position'):
   if isinstance(r.get(k),str):r[k]=PHONE.sub('[phone removed]',r[k])
 return rows
def collapse(rows):
 """Same street, price, size and bedrooms, or same title, price and size: one card, newest first, other links kept."""
 seen={};out=[]
 for r in sorted(rows,key=lambda r:r.get('lastSeen') or '',reverse=True):
  base=(r.get('rentalCategory'),r.get('localPrice'),r.get('area'))
  keys=[base+(r['title'].casefold().strip(),)] if None not in base[1:] else []
  if keys and r.get('geo') and r['geo']!='district':keys.append(base+(r.get('beds'),r['lat'],r['lng']))
  first=next((seen[k] for k in keys if k in seen),None)
  if first:first['alternatives']=[*first['alternatives'],r['url'],*r['alternatives']];continue
  out.append(r)
  for k in keys:seen[k]=r
 return out
def plain(title):return re.sub(r'[^a-z0-9\u0e00-\u0e7f]','',(title or '').casefold())
def same_home(rows):
 """For sale: same price, size and bedrooms in the same building is one card, even when a portal changes its links.
 The first card keeps its id (saved shortlists still find it) and takes link, photo, date and position from the newest."""
 groups={};out=[]
 for r in sorted(rows,key=lambda r:(bool(r.get('review')),r.get('firstSeen') or '',r.get('lastSeen') or '')):
  name=plain(r.get('title'));key=(r.get('localPrice'),r.get('area'),r.get('beds'))
  if None in key or len(name)<6:out.append(r);continue
  first=next((x for n,x in groups.setdefault(key,[]) if n.startswith(name) or name.startswith(n)),None)
  if not first:groups[key].append((name,r));out.append(r);continue
  links=[*first['alternatives'],*r['alternatives']]
  first['mergedIds']=[*first.get('mergedIds',[]),r['id']]  # the app moves saved homes to the remaining card
  if (r.get('lastSeen') or '')>(first.get('lastSeen') or ''):
   links.append(first['url']);first|={k:r[k] for k in ('url','source','lastSeen')}
   if r.get('image'):first['image']=r['image']
   if r.get('geo') and r['geo']!='district':first|={k:r[k] for k in ('lat','lng','geo')}
  else:links.append(r['url'])
  first['alternatives']=[x for x in dict.fromkeys(links) if x!=first['url']]
 return out
GEO=None
def load_geo(workspace):
 global GEO
 try:
  sys.path.insert(0,str(workspace/'scripts'));import geocode;GEO=geocode.Geo();print('geo cache:',len(GEO.urls),'urls',len(GEO.names),'names')
 except Exception as e:print('geo unavailable:',e)
def ownership_of(r):
 group=r.get('review_group')
 if group:return {'foreign_quota_stated':'stated','negative_or_alternative':'restricted'}.get(group,'unknown')
 status=r.get('foreign_status',r.get('foreign_freehold','unknown'))
 return 'stated' if status in ('foreign_eligible','foreign_freehold') else 'restricted' if status in ('local_only','leasehold_or_thai_only') else 'unknown'
def reviews(reports,folder):
 """New observations from completed draft runs (oldest first, so the latest observation wins). Not merged into any master."""
 out=[]
 for journal in sorted((reports/folder).glob('*/journal.json')):
  try:
   if json.loads(journal.read_text()).get('status')!='complete':continue
   state=json.loads((journal.parent/'candidate-state.json').read_text())
  except Exception:continue
  for r in (state.get('review_candidates') or []) + ((state.get('needs_verification') or []) + (state.get('rejected_candidates') or []) if folder=='hcmc-rental-research' else []):
   if not isinstance(r.get('rent_usd' if 'rental' in folder else 'price_usd'),(int,float)):continue
   out.append(r|{'_run':journal.parent.name})
 return out
def cutoff(mode):
 """Unreviewed observations stop being shown after this date: rentals go fast, sales slower."""
 return (dt.date.today()-dt.timedelta(days=45 if mode=='rent' else 90)).isoformat()
def export(rows,city,mode,photos,review_rows=(),oldest=''):
 records={};merged=0;added=0;refreshed=0
 for r in rows:
  if city=='saigon' and mode=='rent' and assess(r)[0]=='rejected':continue
  key=canonical(r.get('link',''))
  price=r.get('rent_usd') if mode=='rent' else r.get('price_usd')
  if not key or not isinstance(price,(int,float)) or price<=0:continue
  ident=hashlib.sha256((f'{city}:{mode}:{key}'+(f":{r.get('rental_category','')}" if city=='saigon' and mode=='rent' else '')).encode()).hexdigest()[:16]
  status=r.get('foreign_status',r.get('foreign_freehold','unknown'))
  ownership=ownership_of(r)
  photo=photos.get(key) or r.get('image_url') or ''
  if photo and not (photo.startswith('https://') or photo.startswith('images/')):photo=''
  row={'id':ident,'city':city,'mode':mode,'title':r.get('title','Untitled listing'),'district':r.get('district') or 'Area not stated','position':r.get('position') or '',
       'price':price,'localPrice':r.get('rent_vnd',r.get('rent_thb')) if mode=='rent' else r.get('price_vnd',r.get('price_thb')),'currency':'VND' if city=='saigon' else 'THB',
       'area':r.get('sqm'),'beds':r.get('bedrooms'),'ownership':ownership,'image':photo,'url':r['link'],'source':r.get('source','Listing source'),
       'lastSeen':r.get('last_seen'),'firstSeen':r.get('first_seen'),'baseScore':r.get('base_score',r.get('score',0)),'notes':r.get('notes',''),
       'watchlist':r.get('watchlist',''),'suspect':bool(r.get('price_suspect')),'depositMonths':r.get('deposit_months'),'advanceMonths':r.get('advance_months'),
       'rentalCategory':r.get('rental_category'),'fitStatus':assess(r)[0] if city=='saigon' and mode=='rent' else None,'fitReason':assess(r)[1] if city=='saigon' and mode=='rent' else None,'listingStatus':r.get('listing_status'),'postedAt':r.get('source_posted_at'),'sourceKind':r.get('source_kind'),'officeExceptionReason':r.get('office_exception_reason'),'workspaceEvidence':r.get('workspace_evidence'),'workstations':r.get('workstations'),'officeUseEvidence':r.get('office_use_evidence'),'locationScope':r.get('office_location_scope'),'sourceGroup':r.get('source_group'),'styleEvidence':r.get('modernist_evidence'),'distPvc':r.get('dist_km_pvc'),'leaseMonths':r.get('min_lease_months'),'furnished':r.get('furnished'),'pets':r.get('pets'),'alternatives':[]}
  geo=GEO.lookup(city,r) if GEO else None
  if geo:row|={'lat':round(geo[0],5),'lng':round(geo[1],5),'geo':geo[2]}
  if ident in records:
   merged+=1;old=records[ident]
   if (row['lastSeen'] or '')>(old['lastSeen'] or ''):row['alternatives']=[old['url']]+old['alternatives'];records[ident]=row
   elif row['url']!=old['url']:old['alternatives'].append(row['url'])
  else:records[ident]=row
 # Draft observations: exact-ID matches refresh date/price on the display copy only; unseen IDs are added as unverified.
 for r in review_rows:
  key=canonical(r.get('link',''));price=r.get('rent_usd') if mode=='rent' else r.get('price_usd')
  if not key:continue
  ident=hashlib.sha256((f'{city}:{mode}:{key}'+(f":{r.get('rental_category','')}" if city=='saigon' and mode=='rent' else '')).encode()).hexdigest()[:16];seen=r.get('last_seen') or r['_run']
  old=records.get(ident)
  if not old and seen<oldest:continue
  if city=='saigon' and mode=='rent':
   if old and seen < (old.get('lastSeen') or ''):continue
   if assess(r)[0]=='rejected':
    records.pop(ident,None)
    continue
  if old and not old.get('review') and not (city=='saigon' and mode=='rent'):
   if seen>(old['lastSeen'] or ''):
    if abs(price-old['price'])>=1:old['notes']=(old.get('notes') or '')+f" | Asking changed from USD {old['price']:,.0f} to USD {price:,.0f} (observed {seen}, unreviewed)."
    old['lastSeen']=seen;old['price']=round(price,2);old['localPrice']=r.get('rent_vnd',r.get('rent_thb',old['localPrice'])) if mode=='rent' else r.get('price_vnd',r.get('price_thb',old['localPrice']));refreshed+=1
   continue
  export_one=export([r],city,mode,photos)[0]
  if not export_one:continue
  row=export_one[0];row['review']=True;row['lastSeen']=seen;row['firstSeen']=r.get('first_seen') or seen
  row['baseScore']=min(row['baseScore'] or 0,80)  # unreviewed rows never outrank reviewed picks on score alone
  if not old:added+=1
  records[ident]=row
 if review_rows:print(f'  {city} {mode}: +{added} new unverified, {refreshed} re-observed')
 return list(records.values()),merged

def localise_images(rows,out):
 """Hotlink-protected thumbnails (e.g. housenow's Next.js proxy needs a same-origin Referer): fetch once, shrink, serve from images/."""
 try:from PIL import Image
 except ImportError:return 0
 n=0
 for row in rows:
  img=row.get('image') or ''
  if not img.startswith('https://') or 'cdn.chotot.com/' in img:continue  # Cho Tot photos load directly
  name=hashlib.sha256(img.encode()).hexdigest()[:24]+'.jpg';path=out/'images'/name
  if not path.exists():
   ref=urlsplit(row['url']);referer=f'{ref.scheme}://{ref.netloc}/'
   src=img
   if '/_next/image' in src:  # Next.js proxies reject bare requests (400); fetch the original instead
    src=dict(parse_qsl(urlsplit(src).query)).get('url',src)
    if 'firebasestorage.googleapis.com' in src and 'alt=media' not in src:src+=('&' if '?' in src else '?')+'alt=media'
   blob=subprocess.run(['curl','-sL','--max-time','20','-e',referer,'-A','Mozilla/5.0',src],capture_output=True).stdout
   try:
    im=Image.open(io.BytesIO(blob)).convert('RGB');im.thumbnail((520,360));im.save(path,'JPEG',quality=78,optimize=True)
   except Exception:continue
  row['image']='images/'+name;n+=1
 return n

def build_hcmc_rental(workflows,reports,out,photos):
 rental=workflows/'hcmc-rental-research/state.json'
 state=json.loads(rental.read_text()) if rental.exists() else {'rows':[],'last_run':None}
 rows,merged=export(state['rows'],'saigon','rent',photos,reviews(reports,'hcmc-rental-research') if reports else (),cutoff('buy'))  # small list: kept as long as sales, its date is on the card
 found=len(rows);rows=scrub(collapse(rows));merged+=found-len(rows)
 data={'city':'saigon','mode':'rent','lastRun':max([state.get('last_run') or '']+[r.get('lastSeen') or '' for r in rows]) or None,'rows':rows,'duplicatesMerged':merged,'status':'available' if rows else 'not-yet-scanned'}
 (out/'data/saigon-rent.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')))
 return data

def main():
 p=argparse.ArgumentParser();p.add_argument('--workflows',type=Path,required=True);p.add_argument('--reports',type=Path);p.add_argument('--only-hcmc-rent',action='store_true');p.add_argument('--workspace',type=Path,default=ROOT.parents[1]);a=p.parse_args();out=ROOT/'docs';(out/'images').mkdir(exist_ok=True)
 load_geo(a.workspace)
 if a.only_hcmc_rent:
  data=build_hcmc_rental(a.workflows,a.reports,out,{})
  path=out/'data/catalog.json';catalog=json.loads(path.read_text()) if path.exists() else []
  catalog=[x for x in catalog if (x['city'],x['mode'])!=('saigon','rent')]
  catalog.append({k:v for k,v in data.items() if k!='rows'}|{'count':len(data['rows']),'file':'saigon-rent.json'})
  path.write_text(json.dumps(catalog));print('Saigon rentals:',len(data['rows']));return
 photos={}
 # Extract existing embedded thumbnails once. Keep the mapping for repeat builds.
 cache=out/'data/photo-index.json'
 if cache.exists():photos=json.loads(cache.read_text())
 for filename in ('bangkok.html','rentals.html'):
  text=(out/filename).read_text();m=re.search(r'<script id="rows" type="application/json">(.*?)</script>',text,re.S)
  if not m:continue
  for r in json.loads(m.group(1)):
   image=r.get('img','');key=canonical(r.get('l',''))
   if not key or not image.startswith('data:image/'):continue
   header,encoded=image.split(',',1);blob=base64.b64decode(encoded);name=hashlib.sha256(blob).hexdigest()[:24]+('.png' if 'png' in header else '.jpg')
   path=out/'images'/name
   if not path.exists():path.write_bytes(blob)
   photos[key]='images/'+name
 cache.write_text(json.dumps(photos,separators=(',',':')))
 catalog=[]
 for city,mode,folder in [('saigon','buy','hcmc-property-research'),('bangkok','buy','bangkok-property-research'),('bangkok','rent','bangkok-rental-research')]:
  state=json.loads((a.workflows/folder/'state.json').read_text());rows,merged=export(state['rows'],city,mode,photos,reviews(a.reports,folder) if a.reports else (),cutoff(mode));scrub(rows)
  if mode=='buy':found=len(rows);rows=same_home(rows);merged+=found-len(rows)
  if city=='saigon':print('  localised saigon thumbnails:',localise_images(rows,out))
  data={'city':city,'mode':mode,'lastRun':max([state.get('last_run') or '']+[r['lastSeen'] or '' for r in rows if r.get('review')]) or None,'rows':rows,'duplicatesMerged':merged,'status':'available','mapped':sum(1 for r in rows if r.get('geo') and r['geo']!='district'),'unverified':sum(1 for r in rows if r.get('review'))}
  file=f'{city}-{mode}.json';(out/'data'/file).write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')))
  catalog.append({k:v for k,v in data.items() if k!='rows'}|{'count':len(rows),'file':file});print(city,mode,len(rows),'merged',merged,'mapped',data['mapped'],'unverified',data['unverified'])
 data=build_hcmc_rental(a.workflows,a.reports,out,photos)
 catalog.append({k:v for k,v in data.items() if k!='rows'}|{'count':len(data['rows']),'file':'saigon-rent.json'})
 (out/'data/catalog.json').write_text(json.dumps(catalog))
if __name__=='__main__':main()
