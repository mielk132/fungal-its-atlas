#!/usr/bin/env python3
"""Auditable ENA discovery, assay screening, and publication linkage for fungal ITS.

Python 3.11+, standard library only. Raw sequencing bytes are never downloaded.
Run `python pipeline/build_inventory.py --help` for supported modes.
"""
from __future__ import annotations
import argparse, concurrent.futures, csv, datetime as dt, gzip, hashlib, io, json
import math, os, re, shutil, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

VERSION = '1.0.0'
ENA = 'https://www.ebi.ac.uk/ena/portal/api/'
ENA_XML = 'https://www.ebi.ac.uk/ena/browser/api/xml/'
EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
COUNTRIES = {'Canada':['Canada'], 'United States':['USA','United States','United States of America','US'], 'Mexico':['Mexico']}
FIELDS = '''run_accession experiment_accession experiment_alias study_accession secondary_study_accession secondary_project sample_accession secondary_sample_accession study_title experiment_title sample_title sample_description description library_name library_strategy library_selection library_source library_construction_protocol target_gene taxonomic_identity_marker scientific_name tax_id tax_lineage instrument_platform instrument_model isolate culture_collection environmental_sample investigation_type country location lat lon collection_date first_public last_updated environment_biome environment_feature environment_material environmental_medium broad_scale_environmental_context local_environmental_context isolation_source host host_scientific_name fastq_ftp submitted_ftp sra_ftp submitted_format read_count base_count'''.split()
ASSAY_FIELDS = ['experiment_title','description','library_name','experiment_alias']
SAMPLE_MARKER_FIELDS = ['target_gene','taxonomic_identity_marker']
CONTEXT_FIELDS = ['study_title','sample_description','sample_title','scientific_name','tax_lineage']
ENV_FIELDS = ['environment_biome','environment_feature','environment_material','environmental_medium','broad_scale_environmental_context','local_environmental_context','isolation_source','sample_title','sample_description']
ITS_RE = re.compile(r'(?<![a-z0-9])its(?:[-_ ]?[12])?(?![a-z0-9])|internal[ -]transcribed[ -]spacer|\b(?:its1f|its3|its4|fits7|gits7|fits9|its86f)\b',re.I)
FUNGAL_RE = re.compile(r'fung(?:al|i|us)|mycobiom|mycorrhiz|mushroom|yeast|ascomyc|basidiomyc|microfung|\bfungi\b',re.I)
NONITS_RE = re.compile(r'(?<![a-z0-9])(?:16s|18s|28s|23s|ssu|lsu|coi|cox1|rbcl|matk)(?![a-z0-9])',re.I)
SHOTGUN_RE = re.compile(r'whole[- ]genome|shotgun|metatranscriptom|rna[- ]?seq|genome sequencing',re.I)
PLANT_RE = re.compile(r'plant(?:s)?(?:\s+\w+){0,2}\s+(?:barcod|its)|plant (?:diversity|metabarcod)|pollen.*(?:its|metabarcod)',re.I)
PROSE_ITS_RE = re.compile(r'(?<![a-zA-Z0-9])ITS(?![a-zA-Z0-9])|(?i:(?<![a-z0-9])its[-_ ]?[12](?![a-z0-9])|internal[ -]transcribed[ -]spacer|\b(?:its1f|its3|its4|fits7|gits7|fits9|its86f)\b)')
COMMUNITY_RE = re.compile(r'communit|metabarcod|mycobiom|microbiom|environmental|diversity|assemblage|metagenom',re.I)
YEAR_RE = re.compile(r'(?<!\d)((?:19|20)\d{2})(?!\d)')
HABITATS = {
 'Forest / woodland':r'forest|woodland|woodlot',
 'Grassland / prairie':r'grassland|prairie|meadow|savanna|rangeland',
 'Agriculture':r'agricultur|cropland|farmland|vineyard|orchard|pasture|maize|wheat|soybean',
 'Wetland / peatland':r'peat|\bbog\b|\bfen\b|wetland|marsh|swamp',
 'Freshwater':r'\blake\b|\briver\b|\bstream\b|freshwater|\bpond\b',
 'Marine / coastal':r'marine|ocean|seawater|estuar|coral|coast|beach',
 'Urban / indoor':r'urban|building|indoor|house dust|hospital',
 'Human / animal-associated':r'\bgut\b|fecal|faecal|\bskin\b|human|clinical|intestin',
 'Air':r'airborne|aerobiom|atmospher|air filter',
 'Arid / desert':r'desert|\barid\b|xeric|dryland',
 'Tundra / alpine':r'tundra|alpine|arctic|permafrost',
 'Plant-associated':r'rhizosphere|endophyt|phyllosphere|\bleaf\b|\bleaves\b|\broot\b',
}

def utcnow(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
def text(row,fields): return ' '.join(str(row.get(k) or '') for k in fields)
def atomic_json(path, value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')),encoding='utf-8');tmp.replace(path)
def request(url,params=None,attempts=4,timeout=90):
    if params:url += ('&' if '?' in url else '?')+urllib.parse.urlencode(params)
    last=None
    for attempt in range(attempts):
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'FungalITSAtlas/1.0 metadata evidence inventory','Accept':'application/json,text/tab-separated-values,application/xml,*/*'})
            return urllib.request.urlopen(req,timeout=timeout)
        except (urllib.error.URLError,TimeoutError,OSError) as e:
            last=e
            if isinstance(e,urllib.error.HTTPError) and e.code not in [408,429,500,502,503,504]:raise
            if attempt+1<attempts:time.sleep(min(20,2**attempt))
    raise last

def normalized_country(value):
    first=str(value or '').split(':',1)[0].strip().casefold().rstrip('.')
    for country,aliases in COUNTRIES.items():
        if first in {a.casefold() for a in aliases}:return country
    return None

def normalized_doi(value):
    s=str(value or '').strip()
    s=re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)','',s,flags=re.I)
    s=urllib.parse.unquote(s).strip().rstrip('.,;')
    return s.casefold() if re.fullmatch(r'10\.\d{4,9}/\S+',s,re.I) else None

def marker_label(value, protocol=''):
    """Avoid calling the primer named ITS2 the ITS2 target region."""
    v=str(value or '');p=str(protocol or '')
    primers=v+' '+p
    # Distinct pairs in a shared protocol must not be mistaken for one full-ITS assay.
    first_pair=bool(re.search(r'\bits1f\b',primers,re.I) and re.search(r'\bits2\b',primers,re.I))
    second_pair=bool(re.search(r'\b(?:fits7|gits7|its3|its86f)\b',primers,re.I) and re.search(r'\bits4\b',primers,re.I))
    if first_pair and second_pair:return 'ITS1 + ITS2 (mixed / full region unresolved)'
    # In primer strings the primer named ITS2 does not mean the ITS2 region.
    if re.search(r'\bits1f\b',primers,re.I) and re.search(r'\bits4\b',primers,re.I):return 'Full ITS'
    if re.search(r'\bits1f\b',primers,re.I) and re.search(r'\bits2\b',primers,re.I):return 'ITS1'
    if re.search(r'\b(?:fits7|gits7|its3|its86f)\b',primers,re.I) and re.search(r'\bits4\b',primers,re.I):return 'ITS2'
    hits1=bool(re.search(r'(?<![a-z0-9])its[-_ ]?1(?![a-z0-9])',v,re.I))
    hits2=bool(re.search(r'(?<![a-z0-9])its[-_ ]?2(?![a-z0-9])',v,re.I))
    if hits1 and hits2:return 'ITS1 + ITS2 (mixed / full region unresolved)'
    if hits1:return 'ITS1'
    if hits2:return 'ITS2'
    primers=v+' '+p
    if re.search(r'\bits1f\b',primers,re.I) and re.search(r'\bits4\b',primers,re.I):return 'Full ITS'
    if re.search(r'\bits1f\b',primers,re.I) and re.search(r'\bits2\b',primers,re.I):return 'ITS1'
    if re.search(r'\b(?:fits7|gits7|its3|its86f)\b',primers,re.I) and re.search(r'\bits4\b',primers,re.I):return 'ITS2'
    return 'ITS unspecified' if ITS_RE.search(primers) else 'Marker unresolved'

def classify(row):
    """Conservative run-level screen. Automated evidence never implies human review."""
    assay=text(row,ASSAY_FIELDS);gene=text(row,SAMPLE_MARKER_FIELDS)
    protocol=str(row.get('library_construction_protocol') or '')
    context=text(row,CONTEXT_FIELDS)
    strategy=str(row.get('library_strategy') or '').upper()
    source=str(row.get('library_source') or '').upper()
    evidence=[];reasons=[]
    direct_its=bool(PROSE_ITS_RE.search(assay));gene_its=bool(ITS_RE.search(gene));protocol_its=bool(PROSE_ITS_RE.search(protocol))
    run_other=bool(NONITS_RE.search(assay));gene_other=bool(NONITS_RE.search(gene));protocol_other=bool(NONITS_RE.search(protocol))
    fungal=bool(FUNGAL_RE.search(assay+' '+gene+' '+protocol+' '+context))
    fungal_assay=bool(FUNGAL_RE.search(assay+' '+gene+' '+protocol))
    for field in ASSAY_FIELDS+SAMPLE_MARKER_FIELDS+['library_construction_protocol']:
        val=str(row.get(field) or '')
        if val and ((ITS_RE if field in SAMPLE_MARKER_FIELDS else PROSE_ITS_RE).search(val) or NONITS_RE.search(val)):evidence.append({'field':field,'value':val[:1000]})
    if direct_its:marker=marker_label(assay)
    elif gene_its:marker=marker_label(gene)
    elif protocol_its:marker=marker_label('',protocol)
    else:marker='Marker unresolved'
    decision='review'
    if str(row.get('instrument_platform') or '').upper()=='CAPILLARY':
        decision='exclude';reasons.append('Capillary/Sanger sequencing is outside the community high-throughput metabarcoding scope.')
    elif re.search(r'single[- ]isolate|isolated strain|pure culture|monoculture',assay+' '+protocol,re.I) and not COMMUNITY_RE.search(context):
        decision='exclude';reasons.append('Explicit single-isolate or pure-culture barcoding, not community metabarcoding.')
    elif run_other and not direct_its:
        decision='exclude';reasons.append('Run/experiment explicitly targets a non-ITS marker; sample or study ITS evidence is not propagated to this run.')
    elif (strategy in {'RNA-SEQ','WGS','WXS','CHIP-SEQ','ATAC-SEQ','HI-C','BISULFITE-SEQ'} or source in {'TRANSCRIPTOMIC','METATRANSCRIPTOMIC'}) and not (direct_its or gene_its or protocol_its):
        decision='exclude';reasons.append('Non-amplicon sequencing strategy/source without conflicting ITS assay evidence.')
    elif SHOTGUN_RE.search(assay) and not direct_its:
        decision='exclude';reasons.append('Run description identifies whole-genome, shotgun, or transcriptomic sequencing.')
    elif PLANT_RE.search(assay+' '+protocol) and not fungal:
        decision='exclude';reasons.append('Explicit plant/pollen ITS barcoding without fungal-target evidence.')
    elif not (direct_its or gene_its or protocol_its):
        if fungal and strategy in {'AMPLICON','OTHER'}:
            reasons.append('Fungal context found, but this run lacks an explicit ITS target; inspect experiment XML or publication.')
        else:
            decision='exclude';reasons.append('No fungal ITS or fungal amplicon evidence in available annotations.')
    elif 'mixed / full region unresolved' in marker:
        reasons.append('Several ITS regions or primer pairs are described; assignment to one run is unresolved.')
    elif run_other or (not direct_its and (gene_other or protocol_other)):
        reasons.append('Several markers are described; run-specific ITS assignment is unresolved.')
    elif strategy not in {'AMPLICON','OTHER'}:
        reasons.append('ITS evidence conflicts with the deposited library strategy; verify the actual assay.')
    elif (row.get('isolate') or row.get('culture_collection') or (source=='GENOMIC' and len(str(row.get('scientific_name','')).split())==2)) and not COMMUNITY_RE.search(assay+' '+protocol+' '+context):
        reasons.append('Possible single-isolate or voucher barcoding; community metabarcoding intent is not established.')
    elif not fungal:
        reasons.append('ITS evidence found, but fungal specificity is not established. Soil or microbiome labels alone are insufficient.')
    else:
        decision='include';reasons.append('Automated candidate: ITS assay evidence and fungal context; requires human verification before census inclusion.')
    if not fungal_assay and fungal:reasons.append('Fungal specificity is supported only by sample/study context.')
    return {'decision':decision,'reasons':reasons,'evidence':evidence,'reviewed':False,'automated':True},marker

def habitat(row):
    sample=text(row,ENV_FIELDS)
    results=[name for name,pat in HABITATS.items() if re.search(pat,sample,re.I)]
    return results or ['Unspecified']

def coordinates(row):
    try:
        lat=float(row.get('lat',''));lon=float(row.get('lon',''))
        if math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180:return lat,lon
    except (ValueError,TypeError):pass
    return None,None

def links(value):
    result=[]
    for url in str(value or '').split(';'):
        url=url.strip()
        if not url:continue
        if url.startswith('ftp://'):url='https://'+url[6:]
        elif not re.match(r'https?://',url):url='https://'+url
        if urllib.parse.urlparse(url).scheme=='https':result.append(url)
    return result

def accession_values(row,pattern,fields):
    return sorted(set(a for field in fields for a in re.findall(pattern,str(row.get(field) or ''))))

def normalize_run(row):
    r={k:str(v or '') for k,v in row.items() if k in FIELDS}
    r['country_deposited']=r.get('country','');r['country']=normalized_country(r.get('country'))
    if not r['country']:return None
    r['bioprojects']=accession_values(r,r'PRJ(?:NA|EB|DB)\d+',['study_accession','secondary_project'])
    r['sra_studies']=accession_values(r,r'[SED]RP\d+',['study_accession','secondary_study_accession'])
    r['bioproject']=r['bioprojects'][0] if r['bioprojects'] else ''
    r['study_id']=(r['bioprojects']+r['sra_studies']+[r.get('study_accession') or r['run_accession']])[0]
    bios=accession_values(r,r'SAM(?:N|EA|D)\d+',['sample_accession','secondary_sample_accession'])
    r['biosample']=bios[0] if bios else ''
    r['screening'],r['marker']=classify(row)
    r['habitats']=habitat(row)
    r['lat'],r['lon']=coordinates(row)
    r['fastq_urls']=links(r.get('fastq_ftp'));r['sra_urls']=links(r.get('sra_ftp'));r['submitted_urls']=links(r.get('submitted_ftp'))
    r['raw_available']=bool(r['fastq_urls'] or r['sra_urls'] or r['submitted_urls'])
    r['raw_availability_basis']='Repository file-link metadata; file bytes not independently downloaded'
    observed_years=sorted(set(YEAR_RE.findall(r.get('collection_date',''))))
    r['collection_years']=observed_years if len(observed_years)==1 else []
    r['collection_year_range']=observed_years if len(observed_years)>1 else []
    r['collection_year_assignment']='interval_unresolved' if len(observed_years)>1 else 'year_resolved' if observed_years else 'missing'
    r['release_years']=sorted(set(YEAR_RE.findall(r.get('first_public',''))))
    r['habitat']=r['habitats'][0]
    return r

def queries(scope='broad'):
    marker_fields=['target_gene','taxonomic_identity_marker','experiment_title','description','library_name','library_construction_protocol','sample_title','sample_description']
    explicit=' OR '.join(f'{f}="*ITS*"' for f in marker_fields)
    explicit+=' OR '+ ' OR '.join(f'{f}="*internal transcribed spacer*"' for f in ['description','experiment_title','library_construction_protocol'])
    fungal=' OR '.join(f'{f}="*{term}*"' for f in ['study_title','scientific_name','sample_description','library_construction_protocol'] for term in ['fung','mycobiom','mycorrhiz'])
    out=[]
    for country,aliases in COUNTRIES.items():
        country_query='('+' OR '.join(f'country="{a}"' for a in aliases)+')'
        out.append({'id':country.lower().replace(' ','_')+'_its_any_strategy','country':country,'pass':'ITS annotation across all strategies','query':f'{country_query} AND ({explicit})'})
        out.append({'id':country.lower().replace(' ','_')+'_fungal_context','country':country,'pass':'Fungal context in AMPLICON / OTHER','query':f'{country_query} AND (library_strategy="AMPLICON" OR library_strategy="OTHER") AND ({fungal})'})
        if scope=='exhaustive':
            out.append({'id':country.lower().replace(' ','_')+'_all_amplicon','country':country,'pass':'All AMPLICON annotations','query':f'{country_query} AND library_strategy="AMPLICON"'})
    return out

def download_query(query,cache,limit=0,refresh=False):
    cache.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256((query['query']+str(limit)+','.join(FIELDS)).encode()).hexdigest()[:16]
    path=cache/(query['id']+'-'+key+'.tsv.gz');receipt=path.with_suffix('.receipt.json')
    if not refresh and path.exists() and receipt.exists():
        r=json.loads(receipt.read_text());r['cached']=True;return path,r
    info={**query,'requested_limit':limit,'started_at':utcnow(),'cached':False,'status':'running','source':'ENA Portal API'}
    print('QUERY',query['id'],flush=True)
    try:
        with request(ENA+'count',{'result':'read_run','query':query['query'],'format':'json'}) as response:info['expected_count']=int(json.load(response)['count'])
        params={'result':'read_run','query':query['query'],'fields':','.join(FIELDS),'format':'tsv','limit':limit}
        tmp=path.with_suffix('.partial')
        with request(ENA+'search',params,timeout=300) as response,gzip.open(tmp,'wb',compresslevel=5) as out:
            head=response.readline()
            if b'run_accession' not in head:raise RuntimeError('Unexpected ENA response header: '+head[:200].decode('utf-8','replace'))
            out.write(head)
            while True:
                chunk=response.read(1024*1024)
                if not chunk:break
                out.write(chunk)
        tmp.replace(path)
        with gzip.open(path,'rt',encoding='utf-8',newline='') as f:info['received_count']=sum(1 for _ in csv.DictReader(f,delimiter='\t'))
        expected=info['expected_count'] if limit==0 else min(info['expected_count'],limit)
        info['status']='complete' if info['received_count']==expected and limit==0 else 'limited' if info['received_count']==expected else 'partial'
        info['finished_at']=utcnow();info['compressed_bytes']=path.stat().st_size
        atomic_json(receipt,info)
        print('DONE',query['id'],info['received_count'],info['status'],flush=True)
        return path,info
    except Exception as e:
        info.update(status='failed',error=str(e)[:600],finished_at=utcnow())
        atomic_json(receipt,info);print('FAILED',query['id'],str(e),flush=True)
        return None,info

def ingest(paths,database):
    con=sqlite3.connect(database)
    con.execute('CREATE TABLE IF NOT EXISTS runs (accession TEXT PRIMARY KEY, study_id TEXT, decision TEXT, country TEXT, data TEXT)')
    con.execute('DELETE FROM runs');counts=Counter()
    for path in paths:
        if not path:continue
        print('SCREEN',path.name,flush=True)
        with gzip.open(path,'rt',encoding='utf-8',newline='') as f:
            rows=[]
            for row in csv.DictReader(f,delimiter='\t'):
                r=normalize_run(row)
                if r:
                    if r['screening']['decision']=='exclude':
                        # Full deposited metadata remain in compressed query caches.
                        # Compact exclusion audit keeps exhaustive multi-million-run scans practical.
                        keep={'run_accession','experiment_accession','study_id','bioproject','sra_studies','sample_accession','biosample','country','country_deposited','library_strategy','library_source','marker','screening'}
                        r={k:v for k,v in r.items() if k in keep}
                    rows.append((r['run_accession'],r['study_id'],r['screening']['decision'],r['country'],json.dumps(r,ensure_ascii=False,separators=(',',':'))))
                if len(rows)>=1000:
                    con.executemany('INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?)',rows);con.commit();rows=[]
            if rows:con.executemany('INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?)',rows);con.commit()
    con.execute('CREATE INDEX IF NOT EXISTS runs_study ON runs(study_id)');con.commit()
    return con

def epmc_search(query,cache):
    key=hashlib.sha256(query.encode()).hexdigest()[:24]
    path=cache/'epmc'/f'{key}.json'
    if path.exists():return json.loads(path.read_text())
    with request(EPMC,{'query':query,'format':'json','resultType':'core','pageSize':100}) as response:d=json.load(response)
    atomic_json(path,d);return d

def prefetch_project_xml(studies,cache,workers=3):
    """ENA Browser accepts comma-separated accessions; cache batches to spare requests."""
    accessions=sorted({(s['bioprojects'][0] if s['bioprojects'] else s['id']) for s in studies})
    missing=[a for a in accessions if not (cache/'xml'/(a+'.xml')).exists()]
    batches=[missing[i:i+40] for i in range(0,len(missing),40)]
    if not batches:return
    (cache/'xml').mkdir(parents=True,exist_ok=True)
    def one(batch):
        try:
            with request(ENA_XML+','.join(batch),timeout=90) as response:root=ET.fromstring(response.read())
            count=0
            for node in root:
                accession=node.get('accession','')
                if accession in batch:
                    (cache/'xml'/(accession+'.xml')).write_bytes(ET.tostring(node,encoding='utf-8'));count+=1
            return count
        except Exception as e:
            print('XML_BATCH_FALLBACK',str(e)[:120],flush=True);return 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:received=sum(pool.map(one,batches))
    print('XML_PREFETCHED',received,'of',len(missing),flush=True)

def lookup_publications(study,cache):
    key=study['id'];receipt=cache/'publications'/f'{key}.json'
    if receipt.exists():
        cached=json.loads(receipt.read_text())
        if cached.get('publication_status')!='lookup_failed':return cached
    papers={};errors=[];checks=[];pmids=set();dois=set()
    accession=study['bioprojects'][0] if study['bioprojects'] else study['id']
    try:
        xmlpath=cache/'xml'/f'{accession}.xml'
        if xmlpath.exists():body=xmlpath.read_bytes()
        else:
            with request(ENA_XML+accession,timeout=40) as resp:body=resp.read()
            xmlpath.parent.mkdir(parents=True,exist_ok=True);xmlpath.write_bytes(body)
        root=ET.fromstring(body)
        for link in root.findall('.//XREF_LINK'):
            db=(link.findtext('DB') or '').casefold();value=(link.findtext('ID') or '').strip()
            if db in {'pubmed','pmid'} and value.isdigit():pmids.add(value)
            if db=='doi' and normalized_doi(value):dois.add(normalized_doi(value))
        checks.append('ENA study XML cross-references')
    except Exception as e:errors.append('ENA XML: '+str(e)[:160])
    accs=study['bioprojects']+study['sra_studies']
    query=' OR '.join('ACCESSION_ID:'+a for a in accs)
    if pmids:query+=' OR '+' OR '.join('EXT_ID:'+v+' AND SRC:MED' for v in sorted(pmids))
    if dois:query+=' OR '+' OR '.join('DOI:"'+v+'"' for v in sorted(dois))
    if query:
        try:
            d=epmc_search(query,cache);checks.append('Europe PMC accession and repository PubMed/DOI cross-references')
            for p in d.get('resultList',{}).get('result',[]):
                doi=normalized_doi(p.get('doi'));pid=p.get('id','');source=p.get('source','')
                article_type=p.get('pubTypeList',{}).get('pubType',[])
                preprint=source=='PPR' or any('preprint' in x.lower() for x in article_type)
                ident=doi or (source+':'+pid)
                if not ident:continue
                source_direct=pid in pmids or (doi and doi in dois)
                papers[ident]={'doi':doi,'title':p.get('title',''),'year':p.get('pubYear'),'source':'ENA cross-reference + Europe PMC' if source_direct else 'Europe PMC accession search','status':'repository_linked' if source_direct else 'candidate_link','kind':'preprint' if preprint else 'article','pmid':pid if source=='MED' else None,'url':'https://doi.org/'+doi if doi else 'https://europepmc.org/article/'+source+'/'+pid,'verified':False}
            if d.get('hitCount',0)>100:errors.append('Europe PMC returned over 100 hits; linkage truncated and needs review.')
        except Exception as e:errors.append('Europe PMC: '+str(e)[:160])
    for doi in dois:
        if doi not in papers:papers[doi]={'doi':doi,'title':'','year':None,'source':'ENA study XML','status':'repository_linked','kind':'unknown','verified':False,'url':'https://doi.org/'+doi}
    result={'publications':list(papers.values()),'publication_status':'linked_needs_review' if papers else 'lookup_failed' if errors else 'no_link_found','publication_checks':checks,'publication_errors':errors}
    atomic_json(receipt,result);return result

def build_studies(con):
    studies=[]
    for (study_id,) in con.execute("SELECT DISTINCT study_id FROM runs WHERE decision != 'exclude' ORDER BY study_id"):
        raw=[json.loads(row[0]) for row in con.execute("SELECT data FROM runs WHERE study_id=? AND decision != 'exclude' ORDER BY accession",(study_id,))]
        if not raw:continue
        union=lambda field:sorted(set(v for r in raw for v in r[field] if v))
        coord={}
        for r in raw:
            if r['lat'] is not None and r['lon'] is not None:
                k=(r['lat'],r['lon'],r['country'])
                if k not in coord:coord[k]={'lat':r['lat'],'lon':r['lon'],'country':r['country'],'sample_accession':r['sample_accession'],'sample_accessions_seen':set(),'status':'deposited_not_geographically_validated'}
                coord[k]['sample_accessions_seen'].add(r['sample_accession'])
        for point in coord.values():point['sample_count']=len(point.pop('sample_accessions_seen'))
        decisions=Counter(r['screening']['decision'] for r in raw)
        study={'id':study_id,'title':raw[0].get('study_title') or study_id,'bioprojects':union('bioprojects'),'sra_studies':union('sra_studies'),'countries':sorted({r['country'] for r in raw}),'markers':sorted({r['marker'] for r in raw}),'habitats':union('habitats'),'collection_years':union('collection_years'),'release_years':union('release_years'),'publications':[],'publication_status':'not_checked','run_count':len(raw),'sample_count':len({r['sample_accession'] for r in raw}),'raw_available_runs':sum(r['raw_available'] for r in raw),'coordinates':list(coord.values()),'screening':{'decision':'review','reviewed':False,'automated_candidate_runs':decisions['include'],'unresolved_runs':decisions['review'],'reasons':['Study contains candidate runs. Human review is required; mixed-marker runs were screened individually.'],'evidence':raw[0]['screening']['evidence'][:3]},'dedup':{'group_id':'study:'+study_id,'basis':'repository study','status':'pending_publication_review'},'runs_file':'data/runs/'+study_id+'.json.gz'}
        studies.append(study)
    return studies

def apply_reviews(studies,review_file):
    if not review_file:return
    doc=json.loads(Path(review_file).read_text(encoding='utf-8'))
    lookup={s['id']:s for s in studies}
    for decision in doc.get('decisions',[]):
        if not isinstance(decision,dict) or not isinstance(decision.get('reason'),str) or not decision['reason'].strip():continue
        sid=decision.get('study_id');value=decision.get('decision')
        if sid not in lookup or value not in {'include','exclude','review'}:continue
        s=lookup[sid]
        s['screening'].update(decision=value,reviewed=value!='review',reviewed_at=decision.get('reviewed_at'),reviewer=decision.get('reviewer','user'),reasons=[decision.get('reason') or 'Manual review'])
        # The array preserves verified links; the single edited link is applied last.
        associations={}
        if isinstance(decision.get('publication_dois'),list):
            for value in decision['publication_dois']:
                doi=normalized_doi(value) if isinstance(value,str) else None
                if doi:associations[doi]=True
        current_doi=normalized_doi(decision.get('doi'))
        if current_doi:associations[current_doi]=decision.get('publication_verified') is True
        for doi,verified in associations.items():
            paper=next((p for p in s['publications'] if p.get('doi')==doi),None)
            if not paper:
                paper={'doi':doi,'title':'','year':None,'source':'Manual review','kind':'unknown','status':'manual_link','url':'https://doi.org/'+doi}
                s['publications'].append(paper)
            paper['verified']=verified
        if associations:
            s['publication_status']='verified_link' if any(p.get('verified') is True for p in s['publications']) else 'linked_needs_review'
        group=decision.get('group_id')
        if isinstance(group,str) and group.strip():s['manual_group_id']=group.strip()

def deduplicate(studies):
    """Group only exact verified DOI sets; never transitive-union through multi-DOI projects."""
    for s in studies:
        verified=sorted({normalized_doi(p.get('doi')) for p in s['publications'] if p.get('verified') and normalized_doi(p.get('doi'))})
        candidates=sorted({normalized_doi(p.get('doi')) for p in s['publications'] if normalized_doi(p.get('doi'))})
        if s.get('manual_group_id'):
            s['dedup']={'group_id':'manual:'+s['manual_group_id'],'basis':'Manual study grouping','status':'reviewed'}
        elif len(verified)==1:
            s['dedup']={'group_id':'doi:'+verified[0],'basis':'Single verified publication DOI','status':'reviewed'}
        elif len(verified)>1:
            s['dedup']={'group_id':'study:'+s['id'],'basis':'Several verified publications: shared project is not proof of same investigation','status':'ambiguous'}
        elif len(candidates)==1:
            s['dedup']={'group_id':'study:'+s['id'],'suggested_group_id':'doi:'+candidates[0],'basis':'One candidate DOI; verify before merging','status':'pending_publication_review'}
        else:s['dedup']={'group_id':'study:'+s['id'],'basis':'No verified unambiguous publication grouping','status':'ambiguous' if len(candidates)>1 else 'pending_publication_review'}

def safe_csv(value):
    if isinstance(value,(list,dict)):value=json.dumps(value,ensure_ascii=False,separators=(',',':'))
    if value is None:return ''
    s=str(value)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) and not re.fullmatch(r'-?\d+(?:\.\d+)?',s) else s

def summarize_runs(con, studies):
    """Count distinct runs and study/sample memberships, preserving overlaps."""
    groups = defaultdict(lambda: {'runs':0,'studies':set(),'samples':set()})
    study_map = {s['id']:s for s in studies}
    for (data,) in con.execute("SELECT data FROM runs WHERE decision!='exclude'"):
        r=json.loads(data);c=r['country']
        buckets=[('by_country',c,''),('by_marker',c,r['marker']),('by_raw_availability',c,'File links present' if r['raw_available'] else 'No file links')]
        buckets += [('by_habitat',c,h) for h in r['habitats']]
        buckets += [('by_collection_year',c,y) for y in (r['collection_years'] or ['Unknown'])]
        buckets += [('by_release_year',c,y) for y in (r['release_years'] or ['Unknown'])]
        years=sorted({str(p['year']) for p in study_map.get(r['study_id'],{}).get('publications',[]) if p.get('year')})
        buckets += [('by_linked_publication_year',c,y) for y in (years or ['No linked year'])]
        for key in buckets:
            g=groups[key];g['runs']+=1;g['studies'].add(r['study_id']);g['samples'].add(r['sample_accession'])
    result=defaultdict(list)
    dimensions={'by_country':'country','by_marker':'marker','by_raw_availability':'raw_availability','by_habitat':'habitat','by_collection_year':'year','by_release_year':'year','by_linked_publication_year':'year'}
    for (name,c,value),g in sorted(groups.items()):
        row={'country':c,'runs':g['runs'],'studies':len(g['studies']),'samples':len(g['samples'])}
        if name!='by_country':row[dimensions[name]]=value
        result[name].append(row)
    return dict(result)

def export(con,studies,receipts,out,scope,limit,lookup_limit):
    out=Path(out);(out/'runs').mkdir(parents=True,exist_ok=True);(out/'exports').mkdir(exist_ok=True)
    study_map={s['id']:s for s in studies}
    run_fields=['run_accession','experiment_accession','study_id','bioproject','sra_studies','sample_accession','biosample','country','country_deposited','location','lat','lon','collection_date','first_public','library_strategy','library_source','target_gene','marker','habitats','raw_available','fastq_urls','sra_urls','submitted_urls','screening','study_title','experiment_title','library_construction_protocol','publication_dois','publication_status']
    with gzip.open(out/'exports'/'candidate_runs.csv.gz','wt',encoding='utf-8',newline='') as f,gzip.open(out/'exports'/'excluded_runs.csv.gz','wt',encoding='utf-8',newline='') as e:
        writers={False:csv.DictWriter(f,fieldnames=run_fields),True:csv.DictWriter(e,fieldnames=run_fields)}
        for w in writers.values():w.writeheader()
        for (data,) in con.execute('SELECT data FROM runs ORDER BY study_id,accession'):
            r=json.loads(data)
            study=study_map.get(r['study_id'],{})
            r['publication_dois']=[p['doi'] for p in study.get('publications',[]) if p.get('doi')]
            r['publication_status']=study.get('publication_status','not_checked')
            writers[r['screening']['decision']=='exclude'].writerow({k:safe_csv(r.get(k)) for k in run_fields})
    for s in studies:
        rows=[json.loads(row[0]) for row in con.execute("SELECT data FROM runs WHERE study_id=? AND decision!='exclude' ORDER BY accession",(s['id'],))]
        target=out/'runs'/(s['id']+'.json.gz')
        temporary=target.with_suffix('.tmp')
        with gzip.open(temporary,'wt',encoding='utf-8',compresslevel=6) as f:json.dump({'schema_version':VERSION,'study_id':s['id'],'runs':rows},f,ensure_ascii=False,separators=(',',':'))
        temporary.replace(target)
        previous=out/'runs'/(s['id']+'.json')
        if previous.exists():previous.unlink()
    # Separate publication table preserves the many-to-many study–paper relation.
    pub_rows=[{'study_id':s['id'],**p} for s in studies for p in s['publications']]
    pub_fields=['study_id','doi','title','year','source','status','kind','pmid','url','verified']
    with (out/'exports'/'publications.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=pub_fields);w.writeheader()
        for p in pub_rows:w.writerow({k:safe_csv(p.get(k)) for k in pub_fields})
    with (out/'exports'/'studies.csv').open('w',encoding='utf-8',newline='') as f:
        cols=['id','title','bioprojects','sra_studies','countries','markers','habitats','collection_years','release_years','run_count','sample_count','raw_available_runs','publication_status','screening','dedup']
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
        for s in studies:w.writerow({k:safe_csv(s.get(k)) for k in cols})
    summaries=summarize_runs(con,studies)
    atomic_json(out/'summaries.json',summaries)
    with (out/'exports'/'summaries.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['dimension','country','category','runs','studies','samples']);w.writeheader()
        for dimension,rows in summaries.items():
            for row in rows:
                category=next((v for k,v in row.items() if k not in {'country','runs','studies','samples'}),'')
                w.writerow({'dimension':dimension,'country':row['country'],'category':safe_csv(category),'runs':row['runs'],'studies':row['studies'],'samples':row['samples']})
    memberships={c:sum(c in s['countries'] for s in studies) for c in COUNTRIES}
    countries=[]
    for c in COUNTRIES:
        relevant=[s for s in studies if c in s['countries']]
        run_count=con.execute("SELECT count(*) FROM runs WHERE country=? AND decision!='exclude'",(c,)).fetchone()[0]
        countries.append({'country':c,'studies':len(relevant),'runs':run_count})
    counts={'candidate_runs':sum(s['run_count'] for s in studies),'sequencing_studies':len(studies),'bioprojects':len({v for s in studies for v in s['bioprojects']}),'linked_publications':len({p['doi'] for p in pub_rows if p.get('doi')}),'verified_publications':len({p['doi'] for p in pub_rows if p.get('doi') and p.get('verified')}),'reviewed_included_studies':sum(s['screening']['reviewed'] and s['screening']['decision']=='include' for s in studies),'countries':memberships,'raw_available_runs':sum(s['raw_available_runs'] for s in studies),'multi_country_studies':sum(len(s['countries'])>1 for s in studies),'discovered_runs':con.execute('SELECT count(*) FROM runs').fetchone()[0],'excluded_runs':con.execute("SELECT count(*) FROM runs WHERE decision='exclude'").fetchone()[0],'publication_deduplicated_verified_studies':len({s['dedup']['group_id'] for s in studies if s['screening']['reviewed'] and s['screening']['decision']=='include' and s['dedup']['status']=='reviewed' and any(p.get('verified') is True for p in s['publications'])}),'reviewed_investigation_groups':len({s['dedup']['group_id'] for s in studies if s['screening']['reviewed'] and s['screening']['decision']=='include' and s['dedup']['status']=='reviewed'})}
    complete=all(r['status']=='complete' for r in receipts)
    all_screened=bool(studies) and all(s['screening']['reviewed'] for s in studies)
    all_dedup=bool(studies) and all(s['dedup']['status']=='reviewed' for s in studies if s['screening']['decision']!='exclude')
    limits=[
        'Configured ENA queries are reproducible discovery searches, not proof of exhaustive recall of all North American fungal studies.',
        'Public samples without a recognized country, missing ITS/fungal text, or nonstandard unindexed metadata may be missed.',
        'Library strategies are submitted annotations; conflicts are queued for review.',
        'All automated candidates require manual assay and fungal-specificity verification before a final scientific census.',
        'No publication match means no link found in the checked sources; it does not establish that a dataset is unpublished.',
        'Publication membership is many-to-many. Several DOIs on a project are not collapsed transitively.',
        'Coordinates are deposited values, not inferred centroids; geographical consistency has not been validated.',
        'Raw availability means public file URLs are recorded; file bytes were not downloaded or integrity checked.',
        'Sampling, first-release, and publication years are separate. Cross-year collection intervals are not assigned to endpoint years. Habitat labels are provisional and can overlap.',
        'Study-summary map points aggregate samples at identical deposited coordinates; every run and sample coordinate remains in the run downloads.'
    ]
    if scope=='broad':limits.insert(1,'Broad scope searches ITS text across library strategies plus fungal AMPLICON/OTHER context. The optional exhaustive scope additionally scans every AMPLICON record in these countries.')
    if limit:limits.insert(0,f'This run used an explicit per-query cap of {limit} and is not a complete extraction.')
    checked=sum(s['publication_status']!='not_checked' for s in studies)
    if checked<len(studies):limits.append(f'Publication linkage checked {checked} of {len(studies)} studies; remaining studies are explicitly not_checked.')
    inventory={'schema_version':VERSION,'generated_at':utcnow(),'status':{'extraction':'complete' if complete else 'partial','screening':'complete' if all_screened else 'in_progress','deduplication':'complete' if all_dedup else 'in_progress'},'coverage':{'scope':scope,'countries':list(COUNTRIES),'includes':'USA sample country includes Alaska and Hawaii when so deposited','census_verified':False,'configured_queries_complete':complete,'queries_completed':sum(r['status']=='complete' for r in receipts),'queries_total':len(receipts),'publication_studies_checked':checked,'publication_studies_failed':sum(s['publication_status']=='lookup_failed' for s in studies),'publication_studies_total':len(studies),'limitations':limits,'country_counts':countries,'sources':[{'name':'ENA Portal API','url':ENA+'search'},{'name':'ENA Browser XML','url':ENA_XML},{'name':'Europe PMC','url':EPMC}]},'queries':receipts,'studies':studies,'counts':counts,'downloads':{'runs':'data/exports/candidate_runs.csv.gz','excluded_runs':'data/exports/excluded_runs.csv.gz','studies':'data/exports/studies.csv','publications':'data/exports/publications.csv','manifest':'data/manifest.json','summaries':'data/exports/summaries.csv'},'summaries':summaries}
    atomic_json(out/'inventory.json',inventory)
    atomic_json(out/'manifest.json',{k:v for k,v in inventory.items() if k!='studies'})
    print(json.dumps(counts,indent=2),flush=True)
    return inventory

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',default='web/data');p.add_argument('--cache',default='.cache/inventory')
    p.add_argument('--scope',choices=['broad','exhaustive'],default='broad',help='exhaustive additionally scans all AMPLICON runs, potentially several GB')
    p.add_argument('--limit',type=int,default=0,help='per-query cap; 0 means all configured query results')
    p.add_argument('--smoke',action='store_true',help='fetch 5 records/query, explicitly partial')
    p.add_argument('--publications',type=int,default=0,help='number of studies to look up; -1 means all, 0 means skip')
    p.add_argument('--workers',type=int,default=3,choices=range(1,5));p.add_argument('--refresh',action='store_true',help='refresh repository and publication caches')
    p.add_argument('--allow-partial',action='store_true',help='permit replacing output after failed/incomplete queries; normally previous data are preserved')
    p.add_argument('--reviews',help='JSON decisions exported by the web app')
    args=p.parse_args(argv)
    if args.limit<0:p.error('--limit cannot be negative')
    if args.publications < -1:p.error('--publications must be -1 or nonnegative')
    cache=Path(args.cache);cache.mkdir(parents=True,exist_ok=True)
    if args.refresh:
        for part in ['publications','xml','epmc']:
            if (cache/part).exists():shutil.rmtree(cache/part)
    limit=5 if args.smoke else args.limit
    qs=queries(args.scope)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        outputs=list(pool.map(lambda q:download_query(q,cache/'ena',limit,args.refresh),qs))
    paths=[x[0] for x in outputs];receipts=[x[1] for x in outputs]
    if not any(paths):raise SystemExit('No repository query succeeded; no inventory has been published.')
    if not args.allow_partial and any(r['status'] in {'failed','partial'} for r in receipts):
        raise SystemExit('At least one query failed or was unexpectedly incomplete. Previous published inventory preserved. Inspect cache receipts, retry, or explicitly use --allow-partial.')
    con=ingest(paths,cache/'inventory.sqlite3');studies=build_studies(con)
    n=len(studies) if args.publications==-1 else min(args.publications,len(studies))
    if n:
        print('PUBLICATIONS',n,flush=True)
        prefetch_project_xml(studies[:n],cache,args.workers)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            for i,(study,found) in enumerate(zip(studies[:n],pool.map(lambda s:lookup_publications(s,cache),studies[:n]))):
                study.update(found)
                if (i+1)%25==0:print('PUBLICATIONS_DONE',i+1,flush=True)
    # Reuse cached link results for studies beyond the lookup limit without extra requests.
    for s in studies[n:]:
        saved=cache/'publications'/(s['id']+'.json')
        if saved.exists():s.update(json.loads(saved.read_text()))
    apply_reviews(studies,args.reviews);deduplicate(studies)
    export(con,studies,receipts,args.out,args.scope,limit,args.publications)
    con.close()
    return 0

if __name__=='__main__':raise SystemExit(main())
