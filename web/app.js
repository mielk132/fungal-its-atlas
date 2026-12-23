/* Fungal ITS Atlas: static evidence workspace, no credentials or analytics. */
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number = value => new Intl.NumberFormat('en-US').format(Number(value) || 0);
const asArray = value => Array.isArray(value) ? value : value ? [value] : [];
const unique = values => [...new Set(values.filter(value => value !== '' && value != null))];
const safeCount = value => Number.isFinite(Number(value)) ? Math.max(0, Number(value)) : 0;
const REVIEW_KEY = 'fungal-its-atlas:reviews:v1';
const PAGE_SIZE = 25;
const ICONS = {
  studies:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  reads:'<path d="M5 4c14 0 0 16 14 16M19 4C5 4 19 20 5 20M7 7h10M9 11h6M9 15h6M7 18h10"/>',
  papers:'<path d="M4 4h7l1 3 1-3h7v15h-7l-1 2-1-2H4zM12 7v14"/>',
  review:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  empty:'<path d="M4 8h6l2 3h8v9H4zM4 8V5h6l2 3h8v3"/>'
};
const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.studies}</svg>`;
const state = { inventory:null, studies:[], config:{}, reviews:{}, view:'overview', page:1, sort:'runs', reportDimension:'by_country', reportCountry:'', map:null, imported:false, runs:new Map(), activeStudy:null, loadError:null };
const views = {
  overview:['Follow the evidence.','From public sequencing records to a transparent study inventory.'],
  studies:['Explore the inventory.','Trace candidate studies to their accessions, sample metadata and raw files.'],
  screening:['Make every decision count.','Review marker evidence, record exclusions and keep an auditable decision trail.'],
  publications:['Connect records to papers.','Reconcile publication links without confusing projects, studies and papers.'],
  methods:['An inventory you can audit.','Understand the search scope, classification rules and limits of the evidence.']
};

function getReviews() {
  try { const parsed = JSON.parse(localStorage.getItem(REVIEW_KEY) || '{}'); return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}; }
  catch { return {}; }
}
function persistReviews() {
  try { localStorage.setItem(REVIEW_KEY, JSON.stringify(state.reviews)); return true; }
  catch { notify('Browser storage is unavailable or full. Export your decisions to keep this work.', 'error'); return false; }
}
function normaliseDoi(value) {
  let text = String(value || '').trim().replace(/^https?:\/\/(?:dx\.)?doi\.org\//i,'').replace(/^doi:\s*/i,'');
  try { text = decodeURIComponent(text); } catch { /* Keep submitted DOI text. */ }
  return /^10\.\d{4,9}\/\S+$/i.test(text) ? text.toLowerCase() : '';
}
function safeURL(value) {
  try { const url = new URL(String(value)); return ['https:','http:'].includes(url.protocol) ? url.href : ''; }
  catch { return ''; }
}
function safeRelativeFile(value) {
  if (!value || typeof value !== 'string') return '';
  try { const url = new URL(value, location.href); return url.origin === location.origin && !value.split('/').includes('..') ? url.href : ''; }
  catch { return ''; }
}
function externalLink(url, label, className='') {
  const safe = safeURL(url);
  return safe ? `<a href="${escapeHTML(safe)}" class="${className}" target="_blank" rel="noopener noreferrer">${escapeHTML(label)}<span class="sr-only"> (opens in a new tab)</span></a>` : escapeHTML(label);
}
function tag(label, type='') { return `<span class="tag ${escapeHTML(type)}">${escapeHTML(label)}</span>`; }
function tagList(values, fallback='Unspecified', type='') { return (asArray(values).length ? asArray(values) : [fallback]).map(value => tag(value,type)).join(''); }
function dateLabel(value) { const date = new Date(value); return Number.isFinite(date.getTime()) ? `${date.toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})} UTC` : 'Not recorded'; }
function trimLabel(value, length=38) { const text = String(value || 'Unspecified'); return text.length > length ? `${text.slice(0,length-1)}…` : text; }
function notify(message, type='') { const box = $('#notice'); box.textContent = message; box.className = `notice ${type}`; box.hidden = false; }
function toast(message) { const box = $('#toast'); box.textContent = message; box.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(()=> { box.hidden = true; },5000); }
function decisionFor(study) { return state.reviews[study.id]?.decision || study.screening?.decision || 'review'; }
function snapshotReview(study) {
  if(!study.screening?.reviewed && !study.screening?.reviewed_at) return null;
  const verified=asArray(study.publications).filter(pub=>pub && typeof pub==='object' && (pub.verified===true||['verified','confirmed','reviewer_confirmed'].includes(pub.status))).map(pub=>normaliseDoi(pub.doi)).filter(Boolean);
  return {study_id:study.id,decision:study.screening.decision||'review',reason:asArray(study.screening.reasons).map(x=>typeof x==='string'?x:JSON.stringify(x)).join('\n')||'Published manual review',doi:verified[0]||'',publication_dois:verified,publication_verified:verified.length>0,group_id:study.manual_group_id||(String(study.dedup?.group_id||'').startsWith('manual:')?String(study.dedup.group_id).slice(7):''),reviewer:study.screening.reviewer||'',reviewed_at:study.screening.reviewed_at||''};
}
function reviewFor(study) { return state.reviews[study.id] || snapshotReview(study); }
function manuallyReviewed(study) { return !!state.reviews[study.id] || study.screening?.reviewed === true || !!study.screening?.reviewed_at; }
function decisionLabel(study) {
  const decision = decisionFor(study);
  if (!manuallyReviewed(study) && decision === 'include') return tag('Marker evidence found','teal');
  return tag(decision === 'include' ? 'Reviewed · include' : decision === 'exclude' ? 'Exclude' : 'Needs review', decision === 'include' ? 'teal' : decision === 'exclude' ? 'red' : 'amber');
}
function publicationList(study) {
  const result = new Map();
  asArray(study.publications).forEach(item => {
    const pub = typeof item === 'string' ? {doi:item} : item;
    const doi = normaliseDoi(pub.doi);
    if (doi) result.set(doi,{...pub,doi,verified:pub.verified === true || ['verified','confirmed','reviewer_confirmed'].includes(pub.status)});
  });
  const review = reviewFor(study);
  if (review) {
    for (const doi of asArray(review.publication_dois).map(normaliseDoi).filter(Boolean)) result.set(doi,{...result.get(doi),doi,source:state.reviews[study.id]?'Local review':'Published review',verified:true});
    const doi=normaliseDoi(review.doi);
    if(doi) result.set(doi,{...result.get(doi),doi,source:state.reviews[study.id]?'Local review':'Published review',verified:review.publication_verified === true});
  }
  return [...result.values()];
}
function normaliseStudy(study, index) {
  const s = {...study};
  s.id = String(s.id || s.study_accession || s.study_key || `unassigned-${index+1}`);
  s.title = String(s.title || s.study_title || 'Untitled sequencing study');
  for (const key of ['bioprojects','sra_studies','countries','markers','habitats','collection_years','release_years','coordinates','publications']) s[key] = asArray(s[key]);
  s.run_count = safeCount(s.run_count ?? s.runs);
  s.sample_count = safeCount(s.sample_count ?? s.samples);
  s.raw_available_runs = safeCount(s.raw_available_runs ?? s.raw_runs);
  s.screening = s.screening && typeof s.screening === 'object' ? s.screening : {decision:'review',reasons:[],evidence:[]};
  s._search = [s.title,s.id,...s.bioprojects,...s.sra_studies,...s.countries,...s.markers,...s.habitats,...s.publications.map(p=>typeof p==='string'?p:JSON.stringify(p))].join(' ').toLowerCase();
  return s;
}
function setInventory(data, imported=false) {
  if (!data || !Array.isArray(data.studies)) throw new Error('This file is not an atlas inventory: the studies array is missing.');
  if (data.studies.some(value => !value || typeof value !== 'object')) throw new Error('Every study must be an object with an accession and metadata.');
  state.inventory = data;
  state.studies = data.studies.map(normaliseStudy);
  state.imported = imported;
  state.loadError = null;
  state.page = 1;
  state.runs.clear();
  populateFilters();
  render();
}
async function loadSnapshot() {
  $('#refresh-button').disabled = true;
  const old = state.inventory;
  try {
    const response = await fetch(`./data/inventory.json?t=${Date.now()}`,{cache:'no-store'});
    if (!response.ok) throw new Error(`Repository snapshot returned HTTP ${response.status}.`);
    setInventory(await response.json());
    $('#notice').hidden = true;
  } catch (error) {
    state.loadError = error.message;
    if (old) notify(`The published snapshot could not be refreshed. Your current inventory and local decisions are retained. ${error.message}`);
    else { state.inventory = null; state.studies = []; populateFilters(); render(); }
  } finally { $('#refresh-button').disabled = false; }
}
function populateSelect(id, values, defaultLabel) {
  const select = $(id), prior = select.value;
  select.innerHTML = `<option value="">${escapeHTML(defaultLabel)}</option>${unique(values).sort((a,b)=>String(a).localeCompare(String(b),undefined,{numeric:true})).map(value=>`<option value="${escapeHTML(value)}">${escapeHTML(value)}</option>`).join('')}`;
  if ([...select.options].some(option=>option.value===prior)) select.value = prior;
}
function studyYears(study, type) {
  const values = type === 'publication' ? publicationList(study).map(pub=>pub.year) : study[`${type}_years`];
  return unique(asArray(values).map(value=>String(value||'')).filter(value=>/^(19|20)\d{2}$/.test(value)));
}
function populateYears() { populateSelect('#year-filter',state.studies.flatMap(study=>studyYears(study,$('#year-type-filter').value)),'All years'); }
function populateFilters() {
  populateSelect('#marker-filter',state.studies.flatMap(study=>study.markers),'All markers');
  populateSelect('#habitat-filter',state.studies.flatMap(study=>study.habitats),'All habitats');
  populateYears();
}
function filteredStudies() {
  const search = $('#search').value.toLowerCase().trim(), country=$('#country-filter').value, marker=$('#marker-filter').value, habitat=$('#habitat-filter').value, year=$('#year-filter').value, yearType=$('#year-type-filter').value, raw=$('#raw-filter').value, decision=$('#decision-filter').value, pub=$('#publication-filter').value;
  return state.studies.filter(s=> {
    if (search && !`${s._search} ${reviewFor(s)?.doi || ''} ${reviewFor(s)?.group_id || ''}`.toLowerCase().includes(search)) return false;
    if (country && !s.countries.includes(country)) return false;
    if (marker && !s.markers.includes(marker)) return false;
    if (habitat && !s.habitats.includes(habitat)) return false;
    if (year && !studyYears(s,yearType).includes(year)) return false;
    if (raw === 'all' && !(s.run_count>0 && s.raw_available_runs>=s.run_count)) return false;
    if (raw === 'some' && !(s.raw_available_runs>0 && s.raw_available_runs<s.run_count)) return false;
    if (raw === 'none' && s.raw_available_runs>0) return false;
    if (decision && decisionFor(s)!==decision) return false;
    const pubs = publicationList(s);
    if (pub==='linked' && !pubs.length) return false;
    if (pub==='unlinked' && pubs.length) return false;
    if (pub==='verified' && !pubs.some(p=>p.verified)) return false;
    return true;
  });
}
function countMemberships(studies,key) { const counts = new Map(); for(const study of studies) for(const val of unique(asArray(study[key]))) counts.set(String(val),(counts.get(String(val))||0)+1); return [...counts].sort((a,b)=>b[1]-a[1]); }
function aggregatePublications(studies) {
  const map = new Map();
  for(const study of studies) for(const pub of publicationList(study)) {
    if(!map.has(pub.doi)) map.set(pub.doi,{...pub,studies:[],verifiedStudies:[]});
    const entry=map.get(pub.doi); entry.studies.push(study);
    if(pub.verified) entry.verifiedStudies.push(study.id);
    if(!entry.title && pub.title) entry.title=pub.title;
    if(!entry.year && pub.year) entry.year=pub.year;
  }
  return [...map.values()].sort((a,b)=>b.studies.length-a.studies.length || a.doi.localeCompare(b.doi));
}
function runTotal(studies) { return studies.reduce((sum,s)=>sum+s.run_count,0); }
function rawTotal(studies) { return studies.reduce((sum,s)=>sum+s.raw_available_runs,0); }
function stageValue(name) { const value=state.inventory?.status?.[name]; return String(value || 'not_started'); }
function statusText(value) { return ({complete:'Query complete',completed:'Query complete',partial:'Partial',in_progress:'In progress',pending:'Pending',not_started:'Not started',failed:'Interrupted',needs_review:'Needs review'})[value] || value.replaceAll('_',' '); }
function setNavigation() {
  let view=location.hash.slice(1);
  if(!views[view]) view='overview';
  state.view=view;
  $('#page-title').textContent=views[view][0]; $('#page-subtitle').textContent=views[view][1];
  $('#breadcrumb-page').textContent=({overview:'OVERVIEW',studies:'STUDIES',screening:'SCREENING',publications:'PUBLICATIONS',methods:'METHODS'})[view];
  $$('.nav-link').forEach(link=> { const active=link.dataset.view===view; link.classList.toggle('active',active); if(active) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current'); });
  $('#filter-panel').hidden = view==='methods';
  $('#export-button').textContent = view==='screening' ? 'Export decisions' : 'Export records';
}
function updateHeader(studies) {
  const loaded=!!state.inventory;
  $('#snapshot-state').classList.toggle('loaded',loaded);
  $('#snapshot-state').innerHTML=`<span class="status-dot"></span>${escapeHTML(loaded ? `${state.imported?'Imported':'Repository'} snapshot · ${dateLabel(state.inventory.generated_at)}` : 'No snapshot loaded')}`;
  $('#footer-date').textContent=loaded ? `Snapshot: ${dateLabel(state.inventory.generated_at)} · Review notes stay in this browser` : 'No verified snapshot loaded';
  $('#nav-study-count').textContent=loaded?number(state.studies.length):'—';
  $('#nav-review-count').textContent=loaded?number(state.studies.filter(s=>!manuallyReviewed(s)||decisionFor(s)==='review').length):'—';
  const banner=$('#coverage-banner');
  if(!loaded) banner.innerHTML='<span class="coverage-symbol" aria-hidden="true">i</span><div><strong>No extraction snapshot has been loaded yet.</strong><p>Run the repository workflow or import its inventory JSON. No example records are counted as research data.</p></div>';
  else {
    const extracted=['complete','completed'].includes(stageValue('extraction'));
    const remaining=state.studies.filter(s=>!manuallyReviewed(s)||decisionFor(s)==='review').length;
    const phrase=extracted?'Configured repository queries finished.':'Repository extraction is partial or still in progress.';
    banner.innerHTML=`<span class="coverage-symbol" aria-hidden="true">i</span><div><strong>${escapeHTML(phrase)} This is a candidate inventory, not a verified continental census.</strong><p>${number(remaining)} sequencing studies still need a completed review. Missing DOI links do not establish that a study is unpublished. Check Methods for query coverage.</p></div>`;
  }
  const active=studies.length!==state.studies.length || ['#search','#country-filter','#marker-filter','#habitat-filter','#year-filter','#raw-filter','#decision-filter','#publication-filter'].some(id=>!!$(id).value);
  $('#filter-summary').hidden=!active;
  $('#filter-summary').innerHTML=`<strong>${number(studies.length)}</strong> of ${number(state.studies.length)} sequencing studies match the current filters. Filters select studies, not individual runs; run totals include all candidate runs in those matching studies.`;
}
function render() {
  setNavigation();
  const studies=filteredStudies();
  updateHeader(studies);
  const target=$('#view-content'); target.setAttribute('aria-busy','false');
  if(state.view==='overview') target.innerHTML=renderOverview(studies);
  if(state.view==='studies') target.innerHTML=renderStudies(studies);
  if(state.view==='screening') target.innerHTML=renderScreening(studies);
  if(state.view==='publications') target.innerHTML=renderPublications(studies);
  if(state.view==='methods') target.innerHTML=renderMethods();
}
function metric(label,value,note,name,primary=false) { return `<article class="metric-card${primary?' primary-metric':''}"><div class="metric-label">${escapeHTML(label)}<span class="metric-icon">${icon(name)}</span></div><div class="metric-value">${state.inventory?number(value):'—'}</div><div class="metric-note">${escapeHTML(note)}</div></article>`; }
function renderMetrics(studies) {
  const reviewed=studies.filter(s=>manuallyReviewed(s)&&decisionFor(s)==='include').length;
  return `<section class="metric-grid" aria-label="Inventory totals">${metric('Sequencing studies',studies.length,'Candidate repository studies','studies',true)}${metric('Runs in matching studies',runTotal(studies),`${number(rawTotal(studies))} with deposited file links`,'reads')}${metric('Linked publication DOIs',aggregatePublications(studies).length,'Candidate links · verification required','papers')}${metric('Reviewed inclusions',reviewed,'Explicit reviewer decisions','review')}</section>`;
}
function chartBars(entries,foot,max=5) {
  if(!entries.length) return '<div class="chart-empty">No records in the current selection.</div>';
  const maximum=Math.max(...entries.map(x=>x[1]),1);
  return entries.slice(0,max).map(([label,count])=>`<div class="bar-row"><div class="bar-label"><span title="${escapeHTML(label)}">${escapeHTML(trimLabel(label,35))}</span><strong>${number(count)}</strong></div><div class="bar-track"><div class="bar-fill" style="width:${count/maximum*100}%"></div></div></div>`).join('')+`<p class="chart-foot">${escapeHTML(foot)}</p>`;
}
function yearChart(studies) {
  const totals=new Map();
  for(const s of studies) { const year=studyYears(s,'release').sort()[0]; if(year) totals.set(year,(totals.get(year)||0)+1); }
  const entries=[...totals].sort((a,b)=>a[0].localeCompare(b[0]));
  if(!entries.length) return '<div class="chart-empty year-chart-empty">Release years are not available.</div>';
  const max=Math.max(...entries.map(x=>x[1]),1), labelInterval=Math.max(1,Math.ceil(entries.length/9));
  return `<div class="year-chart" role="img" aria-label="Studies by first data release year: ${escapeHTML(entries.map(([year,n])=>`${year}: ${n}`).join('; '))}">${entries.map(([year,n],i)=>`<div class="year-column" title="${year}: ${number(n)} studies"><div class="column" style="height:${Math.max(2,n/max*100)}%"></div>${i%labelInterval===0||i===entries.length-1?`<span class="year-label">${year}</span>`:''}</div>`).join('')}</div>`;
}
function renderMap(studies) {
  const points=new Map(); let valid=0;
  for(const s of studies) for(const c of s.coordinates) {
    const rawLat=c.lat??c.latitude,rawLon=c.lon??c.longitude;
    const lat=Number(rawLat),lon=Number(rawLon);
    if(rawLat==null||rawLon==null||String(rawLat).trim()===''||String(rawLon).trim()===''||!Number.isFinite(lat)||!Number.isFinite(lon)||lat<0||lat>85||lon<-180||lon>-45) continue;
    valid++;
    const key=`${lat.toFixed(4)},${lon.toFixed(4)}`;
    if(!points.has(key)) points.set(key,{lat,lon,id:s.id,title:s.title,country:c.country||s.countries.join(', ')});
  }
  const width=600,height=330,left=28,top=8,mapWidth=560,mapHeight=294;
  const project=(lon,lat)=>[left+(lon+180)/135*mapWidth,top+(85-lat)/85*mapHeight];
  const grid=[-170,-140,-110,-80,-50].map(lon=>{const [x]=project(lon,0);return `<path class="grid-line" d="M${x} ${top}V${top+mapHeight}"/><text class="grid-label" x="${x}" y="${height-8}" text-anchor="middle">${Math.abs(lon)}°W</text>`;}).join('')+[20,40,60,80].map(lat=>{const [,y]=project(-180,lat);return `<path class="grid-line" d="M${left} ${y}H${left+mapWidth}"/><text class="grid-label" x="${left-4}" y="${y+3}" text-anchor="end">${lat}°</text>`;}).join('');
  let outlines='';
  if(state.map?.features) for(const f of state.map.features) {
    const geometry=f.geometry; const polygons=geometry.type==='MultiPolygon'?geometry.coordinates:geometry.type==='Polygon'?[geometry.coordinates]:[];
    for(const polygon of polygons) for(const ring of polygon) {
      const pts=ring.filter(p=>p[0]>=-180&&p[0]<=-45&&p[1]>=0&&p[1]<=85);
      if(pts.length<3) continue;
      outlines+=`<path class="country" d="${pts.map((p,i)=>`${i?'L':'M'}${project(...p).map(v=>v.toFixed(1)).join(' ')}`).join('')}Z"/>`;
    }
  }
  const dots=[...points.values()].slice(0,5000).map(p=> {const [x,y]=project(p.lon,p.lat);return `<circle class="point" cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="3.2" data-study="${escapeHTML(p.id)}" tabindex="0" role="button" aria-label="${escapeHTML(`${p.title}; ${p.lat}, ${p.lon}`)}"><title>${escapeHTML(`${p.country} · ${p.lat}, ${p.lon}\n${p.title}`)}</title></circle>`;}).join('');
  return `<div class="map-container"><svg class="coordinate-map" viewBox="0 0 ${width} ${height}" aria-label="Deposited, unvalidated sample coordinates for the selected studies"><defs><clipPath id="map-clip"><rect x="${left}" y="${top}" width="${mapWidth}" height="${mapHeight}"/></clipPath></defs>${grid}<g clip-path="url(#map-clip)">${outlines}${dots}</g></svg>${!dots?'<div class="map-empty"><span>No deposited coordinates to plot in this selection.</span></div>':''}</div><div class="map-caption"><span class="map-legend">${number(Math.min(points.size,5000))} ${points.size>5000?`of ${number(points.size)} `:''}locations · deposited, unvalidated</span><span>${state.map?'Natural Earth · equirectangular':'Longitude / latitude plot'}</span></div>`;
}
function renderPipeline() {
  const extraction=stageValue('extraction'), complete=['complete','completed'].includes(extraction);
  const reviewed=state.studies.filter(manuallyReviewed).length, total=state.studies.length;
  const verified=aggregatePublications(state.studies).filter(p=>p.verifiedStudies.length).length;
  const steps=[['Repository extraction',state.inventory?`${number(total)} candidate studies across the configured queries.`:'ENA metadata and run accessions from three countries.',statusText(extraction),complete?'done':''],['Broader screening',`${number(reviewed)} of ${number(total)} studies have review decisions.`,'Review required','review'],['Publication reconciliation',`${number(verified)} DOI links confirmed by a reviewer.`,'Review required','review']];
  const workflow=state.config.workflow_url || state.config.actions_url;
  return `<article class="card"><div class="card-head"><div><h2>From records to evidence</h2><p class="card-subtitle">Each stage retains its own completion status</p></div>${tag('AUDIT TRAIL','neutral')}</div><div class="pipeline-steps">${steps.map(([title,description,label,cls],i)=>`<div class="pipeline-step"><div class="step-number ${cls}">${cls==='done'?'✓':i+1}</div><div class="step-copy"><h3>${title}</h3><p>${escapeHTML(description)}</p></div>${tag(label,cls==='done'?'teal':cls==='review'?'amber':'neutral')}</div>`).join('')}</div><div class="pipeline-actions"><p>Extraction runs in GitHub Actions.<br>Review decisions stay in your browser.</p>${workflow?externalLink(workflow,'Open workflow ↗'):'<a href="#methods">Setup & methods →</a>'}</div></article>`;
}
function renderOverview(studies) {
  const country=Object.fromEntries(countMemberships(studies,'countries'));
  return `${renderMetrics(studies)}<section class="overview-grid"><article class="card"><div class="card-head"><div><h2>Where the evidence comes from</h2><p class="card-subtitle">Sample collection locations, not author affiliations</p></div>${tag('CAN · USA · MEX','neutral')}</div>${renderMap(studies)}<div class="country-summary">${['Canada','United States','Mexico'].map(name=>`<div><div class="country-name">${name}</div><div class="country-number">${number(country[name]||0)}<small>studies</small></div></div>`).join('')}</div></article>${renderPipeline()}</section><section class="lower-grid"><article class="card"><div class="card-head"><div><h2>Data release through time</h2><p class="card-subtitle">First recorded release year per study</p></div></div><div class="year-chart-wrapper">${yearChart(studies)}</div></article><article class="card"><div class="card-head"><div><h2>Target regions</h2><p class="card-subtitle">Metadata-supported marker assignments</p></div></div><div class="mini-chart">${chartBars(countMemberships(studies,'markers'),'Studies may contain more than one target region.',4)}</div></article><article class="card"><div class="card-head"><div><h2>Habitat context</h2><p class="card-subtitle">Submitted metadata · provisional classification</p></div></div><div class="mini-chart">${chartBars(countMemberships(studies,'habitats'),'Top categories. Habitat memberships can overlap.',4)}</div></article></section>${renderStudyTable(studies,{preview:true})}`;
}
function sortStudies(studies) {
  const result=[...studies];
  if(state.sort==='title') return result.sort((a,b)=>a.title.localeCompare(b.title));
  if(state.sort==='recent') return result.sort((a,b)=>(studyYears(b,'release').sort().at(-1)||'').localeCompare(studyYears(a,'release').sort().at(-1)||''));
  if(state.sort==='review') return result.sort((a,b)=>Number(manuallyReviewed(a))-Number(manuallyReviewed(b))||b.run_count-a.run_count);
  return result.sort((a,b)=>b.run_count-a.run_count);
}
function emptyState(filtered=false) {
  if(filtered) return `<div class="empty-state"><div class="empty-icon">${icon('empty')}</div><h2>No studies match these filters.</h2><p>Try another marker, country or search term. Reset the filters to see the complete loaded snapshot.</p><button class="button secondary" data-action="clear">Reset filters</button></div>`;
  const workflow=state.config.workflow_url||state.config.actions_url;
  return `<div class="empty-state"><div class="empty-icon">${icon('empty')}</div><h2>The inventory starts with a real extraction.</h2><p>${state.loadError?'The published inventory is not available yet. ':''}Run the metadata workflow on GitHub, or import a completed inventory JSON. The application never uses demonstration records as evidence.</p><div class="empty-actions">${workflow?externalLink(workflow,'Run repository workflow ↗','button primary'):''}<button class="button secondary" data-action="import">Import snapshot</button><a class="button secondary" href="#methods">Read the methodology</a></div></div>`;
}
function renderStudyTable(studies,{preview=false,queue=false}={}) {
  const sorted=sortStudies(studies), pages=Math.max(1,Math.ceil(sorted.length/PAGE_SIZE));
  state.page=Math.min(Math.max(1,state.page),pages);
  const rows=preview?sorted.slice(0,5):sorted.slice((state.page-1)*PAGE_SIZE,state.page*PAGE_SIZE);
  const title=queue?'Records to examine':preview?'Inside the inventory':'Sequencing study records';
  return `<article class="card table-card"><div class="table-tools"><div><h2>${title}<span class="tag neutral" style="margin-left:8px">${number(studies.length)}</span></h2><p>${queue?'Screening decisions apply to studies; inspect mixed-marker runs before inclusion.':'One row per repository study. One publication may link to several rows.'}</p></div><div class="controls">${preview?'<a class="text-button" href="#studies">View all studies →</a>':`<label class="sr-only" for="sort-studies">Sort studies</label><select id="sort-studies"><option value="runs"${state.sort==='runs'?' selected':''}>Most runs</option><option value="recent"${state.sort==='recent'?' selected':''}>Latest release</option><option value="title"${state.sort==='title'?' selected':''}>Title A–Z</option><option value="review"${state.sort==='review'?' selected':''}>Unreviewed first</option></select>`}</div></div>${rows.length?`<div class="table-scroll"><table><thead><tr><th scope="col">Study / accession</th><th scope="col">Country</th><th scope="col">Marker</th><th scope="col">Runs</th><th scope="col">Screening</th></tr></thead><tbody>${rows.map(s=>`<tr><td><button class="study-title" data-study="${escapeHTML(s.id)}">${escapeHTML(s.title)}</button><div class="accession-line">${escapeHTML(unique([s.id,...s.bioprojects]).join(' · '))}</div></td><td><div class="cell-stack">${tagList(s.countries,'Missing','neutral')}</div></td><td><div class="cell-stack">${tagList(s.markers,'ITS unspecified','teal')}</div></td><td class="count-cell"><strong>${number(s.run_count)}</strong><small>${number(s.raw_available_runs)} file-linked</small></td><td>${decisionLabel(s)}${publicationList(s).length?`<div class="accession-line">${number(publicationList(s).length)} DOI link${publicationList(s).length===1?'':'s'}</div>`:''}</td></tr>`).join('')}</tbody></table></div>${preview?'<div class="table-caption">Country, marker and habitat totals can overlap when a study spans multiple categories.<a href="#methods">Counting rules ↗</a></div>':`<div class="pagination"><span>Showing ${number((state.page-1)*PAGE_SIZE+1)}–${number(Math.min(state.page*PAGE_SIZE,studies.length))} of ${number(studies.length)} studies</span><div><button data-page="previous" aria-label="Previous page" ${state.page===1?'disabled':''}>←</button><span>${state.page} / ${pages}</span><button data-page="next" aria-label="Next page" ${state.page===pages?'disabled':''}>→</button></div></div>`}`:emptyState(state.studies.length>0)}</article>`;
}
function renderStudies(studies) { return `${renderMetrics(studies)}${renderStudyTable(studies)}`; }
function renderScreening(studies) {
  const completed=studies.filter(s=>manuallyReviewed(s)&&decisionFor(s)!=='review'), included=completed.filter(s=>decisionFor(s)==='include').length,excluded=completed.filter(s=>decisionFor(s)==='exclude').length;
  return `<div class="screening-intro"><article class="card review-summary"><h2>A documented path to inclusion.</h2><p>Inspect marker and fungal-target evidence, sample locations, raw-file links and publication matches. Your decisions are stored locally and can be exported to the extraction workflow.</p><div class="review-progress" role="progressbar" aria-label="Screening decisions completed" aria-valuenow="${completed.length}" aria-valuemin="0" aria-valuemax="${Math.max(studies.length,1)}"><div class="review-progress-fill" style="width:${studies.length?completed.length/studies.length*100:0}%"></div></div><div class="review-stat-row"><div><strong>${number(included)}</strong><span>Reviewed inclusions</span></div><div><strong>${number(excluded)}</strong><span>Reviewed exclusions</span></div><div><strong>${number(studies.length-completed.length)}</strong><span>Still to resolve</span></div></div></article><article class="card review-actions-card"><h3>Your review workspace</h3><p>Notes remain in this browser. Exports merge published manual reviews with your local changes, so earlier curation is retained.</p><button class="button primary" data-action="export-reviews">Export decisions</button><button class="button secondary" data-action="import-reviews">Import decisions</button></article></div><div class="inline-info">A study can contain fungal ITS, other amplicons and non-amplicon experiments. Review the run evidence before including a whole study. An automated marker match is not a completed human review.</div>${renderStudyTable(studies,{queue:true})}`;
}
function renderPublications(studies) {
  const papers=aggregatePublications(studies), verified=papers.filter(p=>p.verifiedStudies.length), linked=studies.filter(s=>publicationList(s).length), multi=studies.filter(s=>publicationList(s).length>1);
  return `<section class="metric-grid">${metric('Unique DOI candidates',papers.length,'Normalized exact DOI groups','papers',true)}${metric('Studies with DOI links',linked.length,'Many-to-many relationships retained','studies')}${metric('Reviewer-confirmed DOIs',verified.length,'At least one verified study–DOI link','review')}${metric('Studies with several DOIs',multi.length,'Publication relationships need review','papers')}</section><div class="inline-info">A repeated DOI groups publication links across projects. It does not automatically merge all connected studies into one investigation. A study with several DOI links remains visible in each publication group. Records without a DOI are “no link found,” not “unpublished.”</div><article class="card table-card"><div class="table-tools"><div><h2>Publication reconciliation</h2><p>Exact normalized DOI groups · ${number(papers.length)} in the current selection</p></div><button class="text-button" data-action="export-publications">Export DOI links</button></div>${papers.length?`<div class="table-scroll"><table class="publications-table"><thead><tr><th>Publication / DOI</th><th>Year</th><th>Linked repository studies</th><th>Evidence</th></tr></thead><tbody>${papers.slice((state.page-1)*PAGE_SIZE,state.page*PAGE_SIZE).map(p=>`<tr><td><div class="publication-title">${escapeHTML(p.title||'Publication title not provided')}</div>${externalLink(`https://doi.org/${p.doi}`,p.doi,'doi-link')}</td><td>${escapeHTML(p.year||'—')}</td><td><div class="cell-stack" style="max-width:250px">${p.studies.map(s=>`<button class="study-chip-button" data-study="${escapeHTML(s.id)}">${escapeHTML(s.id)}</button>`).join('')}</div></td><td>${p.verifiedStudies.length?tag(`${p.verifiedStudies.length} link${p.verifiedStudies.length===1?'':'s'} confirmed`,'teal'):tag('Candidate match','amber')}</td></tr>`).join('')}</tbody></table></div><div class="pagination"><span>${number(papers.length)} unique DOI groups; ${number(linked.length)} linked studies</span><div><button data-page="previous" aria-label="Previous publication page" ${state.page===1?'disabled':''}>←</button><span>${state.page} / ${Math.max(1,Math.ceil(papers.length/PAGE_SIZE))}</span><button data-page="next" aria-label="Next publication page" ${state.page>=Math.ceil(papers.length/PAGE_SIZE)?'disabled':''}>→</button></div></div>`:`<div class="empty-state"><div class="empty-icon">${icon('papers')}</div><h2>No publication links in this selection.</h2><p>Publication searches may not have run, or no accession-linked DOI was found. You can verify a DOI in a study’s review panel. A missing link is not evidence of an unpublished dataset.</p></div>`}</article>`;
}
const REPORT_DIMENSIONS = {by_country:'Country',by_marker:'Fungal marker',by_habitat:'Habitat',by_collection_year:'Collection year',by_release_year:'Data release year',by_linked_publication_year:'Linked publication year',by_raw_availability:'Raw-file availability'};
function selectedReportRows() {
  return asArray(state.inventory?.summaries?.[state.reportDimension]).filter(row=>!state.reportCountry||row.country===state.reportCountry);
}
function renderSummaryReport() {
  const available=Object.keys(REPORT_DIMENSIONS).filter(key=>Array.isArray(state.inventory?.summaries?.[key]));
  if(!available.length) return '';
  if(!available.includes(state.reportDimension)) state.reportDimension=available[0];
  const rows=selectedReportRows(),category=row=>row.marker||row.habitat||row.year||row.raw_availability||'All candidate runs';
  return `<article class="card methods-card wide"><p class="eyebrow">EXACT RUN-LEVEL REPORTS</p><h2>Counts in the published snapshot.</h2><p>These totals are calculated from individual candidate run records. They cover the whole snapshot and are independent of the study filters and your local review notes. Multi-country studies, habitats and collection-year ranges can overlap; counts across categories need not add up to the unique total.</p><div class="report-controls"><label>Report<select id="report-dimension">${available.map(key=>`<option value="${key}"${state.reportDimension===key?' selected':''}>${REPORT_DIMENSIONS[key]}</option>`).join('')}</select></label><label>Sample country<select id="report-country"><option value="">All countries</option>${['Canada','United States','Mexico'].map(name=>`<option${state.reportCountry===name?' selected':''}>${name}</option>`).join('')}</select></label><button class="button secondary" data-action="export-summary">Export this report</button></div><div class="table-scroll"><table><thead><tr><th>Country</th><th>${escapeHTML(REPORT_DIMENSIONS[state.reportDimension])}</th><th>Candidate runs</th><th>Unique samples</th><th>Study memberships</th></tr></thead><tbody>${rows.slice(0,250).map(row=>`<tr><td>${escapeHTML(row.country)}</td><td>${escapeHTML(category(row))}</td><td>${number(row.runs)}</td><td>${number(row.samples)}</td><td>${number(row.studies)}</td></tr>`).join('')}</tbody></table></div><p class="chart-foot">${number(rows.length)} report rows${rows.length>250?' · showing the first 250; export includes every row':''}. Linked publication-year counts use candidate publication associations, not confirmed publication dates.</p></article>`;
}
function renderMethods() {
  const coverage=state.inventory?.coverage || {}, queries=asArray(state.inventory?.queries), counts=state.inventory?.counts || {};
  const files=state.inventory?.downloads || state.inventory?.files || {};
  const downloads=Object.entries(files).filter(([,v])=>typeof v==='string'&&safeRelativeFile(v));
  return `<div class="methods-grid"><article class="card methods-card"><p class="eyebrow">SCOPE & EVIDENCE</p><h2>What this inventory counts.</h2><p>The atlas assembles candidate fungal ITS1 / ITS2 amplicon records sampled in Canada, the United States and Mexico, including Alaska and Hawaii. Location is taken from deposited sample metadata. A repository study is not necessarily one research publication or one independent investigation.</p><dl><div class="definition-row"><dt>Run</dt><dd>A unique public SRR, ERR or DRR accession. File links indicate deposited-read availability; they do not prove every read is fungal.</dd></div><div class="definition-row"><dt>Repository study</dt><dd>An SRA / ENA study grouping sequencing experiments and samples. It can contain several markers, countries or publications.</dd></div><div class="definition-row"><dt>BioProject</dt><dd>A project accession that may group several studies. BioProject totals are distinct from publication totals.</dd></div><div class="definition-row"><dt>Publication</dt><dd>An exact normalized DOI group. Candidate accession matches need verification; a missing DOI does not mean “unpublished.”</dd></div><div class="definition-row"><dt>Investigation</dt><dd>A reviewer-defined research unit. Related datasets and publications are not merged solely because their links overlap.</dd></div></dl></article><article class="card methods-card"><p class="eyebrow">WORKFLOW</p><h2>From repository to review.</h2><ol><li><strong>Extract:</strong> run the configured ENA queries from GitHub Actions. The workflow records query text, fetch status and retrieval coverage.</li><li><strong>Screen:</strong> inspect the fungal target, ITS region, amplicon method and sample geography. Broad searches retain uncertain metadata for review.</li><li><strong>Link:</strong> inspect accession-associated publication matches, verify the DOI and distinguish a paper from a data deposit.</li><li><strong>Reconcile:</strong> group verified relationships, retain multi-country studies, and record every include/exclude decision with a reason.</li><li><strong>Export:</strong> save decisions as JSON, apply them in the pipeline and publish the next metadata snapshot.</li></ol><p>GitHub Pages serves the results. Repository maintainers run the extraction workflow in GitHub Actions; no GitHub token is entered into this application.</p><div class="method-links">${state.config.workflow_url?externalLink(state.config.workflow_url,'Extraction workflow ↗'):''}${state.config.repository_url?externalLink(state.config.repository_url,'Source repository ↗'):''}</div></article><article class="card methods-card"><p class="eyebrow">COUNTING & CLASSIFICATION</p><h2>Keep the denominators clear.</h2><ul><li>Country, marker and habitat filters select whole studies. Run metrics include all candidate runs in the selected studies, including runs from other countries or markers in a mixed study. Country, marker and habitat charts count study memberships; their sums can exceed unique studies.</li><li>Release-year charts use each study’s earliest available data-release year. Filters can instead use collection or publication year.</li><li>Habitat labels are provisional summaries of submitted metadata. Missing details remain unspecified.</li><li>The coordinate plot uses supplied sample coordinates only. It does not infer positions from country names. At most 5,000 unique locations are rendered.</li><li>ITS primers can have names that resemble target regions. Fungal specificity and the actual amplified region require evidence, especially for mixed-marker projects.</li><li>Raw-file availability reflects deposited file URLs. The browser does not download or validate the sequencing reads themselves.</li></ul></article><article class="card methods-card"><p class="eyebrow">LOCAL REVIEW & REPRODUCIBILITY</p><h2>Your decisions remain traceable.</h2><p>Review decisions are stored in this browser’s local storage, keyed by study accession. They are not silently uploaded. Export the decision JSON before changing browser or device. Exports merge published manual reviews with local changes, preserving earlier curation. Commit the merged file when you want the workflow to apply it.</p><p>A record can be included, excluded or left for review. A reason is required. A DOI can be entered and explicitly verified; a reviewer-defined group can document a shared investigation without automatically joining all DOI relationships.</p><div class="method-links"><button class="button secondary" data-action="export-reviews">Export decisions</button><button class="button secondary" data-action="import-reviews">Import decisions</button><button class="button secondary" data-action="export-inventory">Download loaded snapshot</button></div><h3>Primary documentation</h3><div class="method-links">${externalLink('https://ena-docs.readthedocs.io/en/latest/retrieval/programmatic-access/advanced-search.html','ENA Portal API ↗')}${externalLink('https://www.ncbi.nlm.nih.gov/sra/docs/','NCBI SRA ↗')}${externalLink('https://europepmc.org/RestfulWebService','Europe PMC ↗')}${externalLink('https://www.naturalearthdata.com/about/terms-of-use/','Natural Earth basemap ↗')}</div></article>${renderSummaryReport()}<article class="card methods-card wide"><p class="eyebrow">CURRENT SNAPSHOT</p><h2>Coverage & provenance.</h2>${state.inventory?`<p>Generated ${escapeHTML(dateLabel(state.inventory.generated_at))}. Schema ${escapeHTML(state.inventory.schema_version||'not specified')}. ${state.imported?'This snapshot was imported locally.':'This snapshot was loaded from the repository.'}</p><pre class="provenance-pre">${escapeHTML(JSON.stringify({status:state.inventory.status,coverage,counts},null,2))}</pre>${downloads.length?`<h3>Snapshot files</h3><div class="method-links">${downloads.map(([label,path])=>`<a href="${escapeHTML(safeRelativeFile(path))}" download>${escapeHTML(label)}</a>`).join('')}</div>`:''}<h3>Recorded repository queries</h3>${queries.length?`<div class="query-list">${queries.map((q,i)=>`<details class="query-item"><summary>${escapeHTML(q.label||q.name||q.country||`Query ${i+1}`)}${q.status?` · ${escapeHTML(q.status)}`:''}</summary><pre>${escapeHTML(typeof q==='string'?q:JSON.stringify(q,null,2))}</pre></details>`).join('')}</div>`:'<p>No query log was included in this inventory. Check the pipeline artifacts before treating the extraction as complete.</p>'}`:'<p>No snapshot is currently loaded. The first successful workflow run will provide the source metadata, counts and extraction coverage here.</p>'}</article></div>`;
}

async function openStudy(id) {
  const study=state.studies.find(s=>s.id===id); if(!study) return;
  state.activeStudy=id;
  const pubs=publicationList(study), review=reviewFor(study)||{}, reasons=asArray(study.screening?.reasons), evidence=asArray(study.screening?.evidence), country=study.countries.join(' · ')||'Not reported';
  const displayedDoi=review.doi||asArray(review.publication_dois)[0]||'';
  const displayedVerified=review.doi?review.publication_verified:pubs.some(pub=>pub.doi===normaliseDoi(displayedDoi)&&pub.verified);
  const evidenceText=evidence.map(e=>typeof e==='string'?e:JSON.stringify(e));
  $('#dialog-content').innerHTML=`<header class="dialog-head"><p class="eyebrow">REPOSITORY STUDY / ${escapeHTML(study.id)}</p><h2 id="dialog-title">${escapeHTML(study.title)}</h2><div class="dialog-accessions">${unique([study.id,...study.sra_studies]).map(a=>externalLink(`https://www.ebi.ac.uk/ena/browser/view/${encodeURIComponent(a)}`,a+' ↗')).join('')}${study.bioprojects.map(a=>externalLink(`https://www.ncbi.nlm.nih.gov/bioproject/${encodeURIComponent(a)}`,a+' ↗')).join('')}</div></header><div class="dialog-body"><div class="detail-summary"><div><label>Sample countries</label><strong>${escapeHTML(country)}</strong></div><div><label>Candidate runs</label><strong>${number(study.run_count)} · ${number(study.sample_count)} samples</strong></div><div><label>Raw-file links</label><strong>${number(study.raw_available_runs)} of ${number(study.run_count)} runs</strong></div><div><label>First data release</label><strong>${escapeHTML(studyYears(study,'release').sort()[0]||'Not reported')}</strong></div></div><div class="detail-columns"><div><section class="detail-section"><h3>Screening evidence</h3>${decisionLabel(study)}<p><strong>Target regions</strong></p>${tagList(study.markers,'ITS unspecified','teal')}<p><strong>Habitat context</strong></p>${tagList(study.habitats,'Unspecified','neutral')}${reasons.length?`<ul>${reasons.map(x=>`<li>${escapeHTML(typeof x==='string'?x:JSON.stringify(x))}</li>`).join('')}</ul>`:'<p>No automated screening explanation was supplied. Inspect experiment metadata and the publication before making a decision.</p>'}${evidenceText.length?`<details><summary class="text-button">Submitted evidence (${evidenceText.length})</summary><ul>${evidenceText.map(x=>`<li class="evidence-value">${escapeHTML(x)}</li>`).join('')}</ul></details>`:''}<p>Study-level inclusion does not reclassify unrelated runs in a mixed-marker project.</p></section><section class="detail-section"><h3>Publication relationships</h3>${pubs.length?pubs.map(p=>`<p>${externalLink(`https://doi.org/${p.doi}`,p.doi,'doi-link')}<br>${escapeHTML(p.title||'Title not supplied')} ${p.year?`(${escapeHTML(p.year)})`:''}<br>${tag(p.verified?'Reviewer confirmed':'Candidate match',p.verified?'teal':'amber')}${p.source?` <span class="review-meta">${escapeHTML(typeof p.source==='string'?p.source:JSON.stringify(p.source))}</span>`:''}</p>`).join(''):'<p>No DOI link is currently recorded. The dataset’s publication status is unresolved.</p>'}<p>Repository grouping: ${escapeHTML(study.dedup?.group_id||'not reconciled')}<br>Basis: ${escapeHTML(study.dedup?.basis||'No confirmed publication grouping')}</p></section></div><section class="detail-section"><h3>Record your review</h3><form class="review-form" id="review-form" data-study="${escapeHTML(study.id)}"><label>Decision<select name="decision"><option value="review"${(review.decision||'review')==='review'?' selected':''}>Needs review</option><option value="include"${review.decision==='include'?' selected':''}>Include in the screened inventory</option><option value="exclude"${review.decision==='exclude'?' selected':''}>Exclude from the screened inventory</option></select></label><label>Reason / supporting evidence <span class="sr-only">required</span><textarea name="reason" required maxlength="8000" placeholder="Explain the target marker, fungal specificity, methods or exclusion…">${escapeHTML(review.reason||'')}</textarea></label><label>Publication DOI, if confirmed<input name="doi" value="${escapeHTML(displayedDoi)}" placeholder="10.xxxx/example or https://doi.org/…" maxlength="500"></label><label class="checkbox-label"><input name="publication_verified" type="checkbox" ${displayedVerified?'checked':''}><span>I checked that this publication reports this study’s sequencing dataset.</span></label><label>Investigation group, optional<input name="group_id" value="${escapeHTML(review.group_id||'')}" placeholder="A stable name for related investigations" maxlength="200"></label><label>Reviewer, optional<input name="reviewer" value="${escapeHTML(review.reviewer||'')}" placeholder="Name or initials" maxlength="150"></label><div class="form-row"><button class="button primary" type="submit">Save review locally</button>${state.reviews[study.id]?'<button class="text-button" type="button" data-action="remove-review">Remove local override</button>':''}</div><p class="review-meta">${review.reviewed_at?`Last saved ${escapeHTML(dateLabel(review.reviewed_at))}. `:''}Your notes stay in this browser. Export decisions to preserve and apply them in the pipeline.</p></form></section></div><section class="detail-section"><div class="runs-meta"><h3>Run-level evidence</h3><span class="tag neutral">${number(study.run_count)} candidate runs</span></div><div id="run-detail-content"><p>${study.runs_file?'Loading run metadata…':'No separate run file is included in this snapshot.'}</p></div></section></div>`;
  const dialog=$('#study-dialog'); if(!dialog.open) dialog.showModal();
  $('#review-form').addEventListener('submit',saveReview);
  if(study.runs_file) await loadRuns(study);
}
async function loadRuns(study) {
  const url=safeRelativeFile(study.runs_file);
  const target=()=>state.activeStudy===study.id?$('#run-detail-content'):null;
  if(!url) {if(target()) target().textContent='The run-file path is missing or points outside this site.';return;}
  try {
    let rows=state.runs.get(study.id);
    if(!rows) {
      const response=await fetch(url); if(!response.ok) throw new Error(`HTTP ${response.status}`);
      let data;
      if (new URL(url).pathname.endsWith('.gz')) {
        if (typeof DecompressionStream === 'undefined') throw new Error('This browser cannot decompress the run file. Download it from the repository or use a current browser');
        const buffer=await response.arrayBuffer();
        data=await new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
      } else data=await response.json();
      if (!Array.isArray(data) && data.study_id && data.study_id !== study.id) throw new Error('The run file identifies a different repository study');
      rows=Array.isArray(data)?data:asArray(data.runs); state.runs.set(study.id,rows);
    }
    if(!target()) return;
    target().innerHTML=`<div class="runs-meta"><p>Showing the first ${number(Math.min(rows.length,100))} of ${number(rows.length)} candidate run records.</p><button class="text-button" data-action="export-runs">Export run CSV</button></div>${state.imported?'<p>Run metadata is resolved relative to this site. For an imported snapshot, use its accompanying run files to verify provenance.</p>':''}<div class="run-table-container"><table><thead><tr><th>Run / sample</th><th>Country / collection</th><th>Marker / assay</th><th>Coordinates</th><th>Raw files</th></tr></thead><tbody>${rows.slice(0,100).map(r=> {const run=r.run_accession||r.id||'',bio=r.biosample||r.secondary_sample_accession||r.sample_accession||'',lat=r.lat??r.latitude,lon=r.lon??r.longitude;const urls=unique([...asArray(r.fastq_urls),...asArray(r.sra_urls),...asArray(r.submitted_urls)]).filter(safeURL);return `<tr><td>${externalLink(`https://www.ebi.ac.uk/ena/browser/view/${encodeURIComponent(run)}`,run)}<br><span class="review-meta">${escapeHTML(bio)}</span></td><td>${escapeHTML(r.country||r.country_normalized||'Not reported')}<br><span class="review-meta">${escapeHTML(r.collection_date||'')}</span></td><td>${escapeHTML(r.marker||r.target_gene||'Unspecified')}<br><span class="review-meta">${escapeHTML(r.library_strategy||'')} · ${escapeHTML(r.screening?.decision||'review')}</span></td><td>${lat!==''&&lat!=null&&lon!==''&&lon!=null?`${escapeHTML(lat)}, ${escapeHTML(lon)}`:'Missing'}</td><td><div class="run-links">${urls.length?urls.slice(0,3).map((u,i)=>externalLink(u,`Read file ${i+1} ↗`)).join(''):(r.raw_available?'<span class="review-meta">Deposited link in source metadata</span>':'No link found')}</div></td></tr>`;}).join('')}</tbody></table></div>`;
  } catch(error) { if(target()) target().innerHTML=`<p>Run metadata could not be loaded (${escapeHTML(error.message)}). The study summary is retained; open the repository accession to inspect the source.</p>`; }
}
function saveReview(event) {
  event.preventDefault(); const form=event.target, data=new FormData(form), studyId=form.dataset.study;
  const reason=String(data.get('reason')||'').trim(); if(!reason) { form.elements.reason.setCustomValidity('A reason is required for an auditable decision.'); form.elements.reason.reportValidity(); return; } form.elements.reason.setCustomValidity('');
  const entered=String(data.get('doi')||'').trim(), doi=normaliseDoi(entered), verified=data.get('publication_verified')==='on';
  if(entered&&!doi) { form.elements.doi.setCustomValidity('Enter a valid DOI, for example 10.1234/article, or leave this blank.'); form.elements.doi.reportValidity();return; } form.elements.doi.setCustomValidity('');
  if(verified&&!doi) { form.elements.doi.setCustomValidity('A DOI is required when marking the publication link as verified.');form.elements.doi.reportValidity();return; }
  const study=state.studies.find(s=>s.id===studyId);
  const preserved=study?publicationList(study).filter(pub=>pub.verified&&pub.doi!==doi).map(pub=>pub.doi):[];
  const verifiedDois=unique([...preserved,...(verified&&doi?[doi]:[])]);
  state.reviews[studyId]={study_id:studyId,decision:String(data.get('decision')),reason,doi,publication_verified:verified,publication_dois:verifiedDois,group_id:String(data.get('group_id')||'').trim(),reviewer:String(data.get('reviewer')||'').trim(),reviewed_at:new Date().toISOString()};
  persistReviews(); render(); toast('Review saved in this browser. Export decisions to preserve your work.'); openStudy(studyId);
}
function removeReview() { if(!state.activeStudy) return; delete state.reviews[state.activeStudy]; persistReviews(); const id=state.activeStudy;render();openStudy(id);toast('Local override removed. The original snapshot decision is restored.'); }
function csvCell(value) { let str=typeof value==='object'&&value!==null?JSON.stringify(value):String(value??''); if(/^[\s]*[=+\-@]/.test(str)||/^[\t\r\n]/.test(str)) str=`'${str}`; return `"${str.replaceAll('"','""')}"`; }
function download(content,name,mime='application/json') { const url=URL.createObjectURL(new Blob([content],{type:mime}));const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000); }
function downloadCSV(rows,headers,name) { download('\uFEFF'+[headers.map(csvCell).join(','),...rows.map(row=>headers.map(h=>csvCell(row[h])).join(','))].join('\r\n'),name,'text/csv;charset=utf-8'); }
function exportStudies() {
  if(!state.inventory) {toast('Load a repository snapshot before exporting records.');return;}
  const studies=filteredStudies(),headers=['study_id','title','bioprojects','sra_studies','countries','markers','habitats','collection_years','release_years','candidate_runs','samples','raw_file_linked_runs','screening_decision','reviewed','review_reason','publication_dois','verified_publication_dois','investigation_group','reviewed_at'];
  const rows=studies.map(s=>({study_id:s.id,title:s.title,bioprojects:s.bioprojects.join('; '),sra_studies:s.sra_studies.join('; '),countries:s.countries.join('; '),markers:s.markers.join('; '),habitats:s.habitats.join('; '),collection_years:s.collection_years.join('; '),release_years:s.release_years.join('; '),candidate_runs:s.run_count,samples:s.sample_count,raw_file_linked_runs:s.raw_available_runs,screening_decision:decisionFor(s),reviewed:manuallyReviewed(s),review_reason:reviewFor(s)?.reason||asArray(s.screening?.reasons).join('; '),publication_dois:publicationList(s).map(p=>p.doi).join('; '),verified_publication_dois:publicationList(s).filter(p=>p.verified).map(p=>p.doi).join('; '),investigation_group:reviewFor(s)?.group_id||s.dedup?.group_id||'',reviewed_at:reviewFor(s)?.reviewed_at||s.screening?.reviewed_at||''}));
  downloadCSV(rows,headers,'fungal-its-studies.csv');toast(`Exported ${number(rows.length)} filtered study records.`);
}
function mergedReviewDecisions() {
  const merged={...state.reviews};
  for(const study of state.studies) {
    const review=reviewFor(study); if(!review) continue;
    merged[study.id]={...review,publication_dois:publicationList(study).filter(pub=>pub.verified).map(pub=>pub.doi)};
  }
  return Object.values(merged);
}
function exportReviews() { const decisions=mergedReviewDecisions();download(JSON.stringify({schema_version:'1.0.0',exported_at:new Date().toISOString(),inventory_generated_at:state.inventory?.generated_at||null,decisions},null,2),'fungal-its-review-decisions.json');toast(`Exported ${number(decisions.length)} decisions, including published reviews and local changes.`); }
function exportPublications() { const rows=aggregatePublications(filteredStudies()).flatMap(p=>p.studies.map(s=>({doi:p.doi,title:p.title||'',publication_year:p.year||'',study_id:s.id,bioprojects:s.bioprojects.join('; '),countries:s.countries.join('; '),link_verified:p.verifiedStudies.includes(s.id)})));downloadCSV(rows,['doi','title','publication_year','study_id','bioprojects','countries','link_verified'],'fungal-its-publication-links.csv');toast(`Exported ${number(rows.length)} study–DOI relationships.`); }
function exportSummary() { const rows=selectedReportRows().map(row=>({country:row.country,category:row.marker||row.habitat||row.year||row.raw_availability||'All candidate runs',candidate_runs:row.runs,unique_samples:row.samples,study_memberships:row.studies}));downloadCSV(rows,['country','category','candidate_runs','unique_samples','study_memberships'],`fungal-its-${state.reportDimension}.csv`);toast(`Exported ${number(rows.length)} run-level summary rows.`); }
function exportRuns() { const rows=state.runs.get(state.activeStudy);if(!rows)return;const headers=['run_accession','experiment_accession','study_id','study_accession','secondary_study_accession','bioproject','bioprojects','sra_studies','sample_accession','biosample','country','country_deposited','location','lat','lon','collection_date','first_public','library_strategy','library_source','target_gene','marker','habitats','raw_available','fastq_urls','sra_urls','submitted_urls','screening'];downloadCSV(rows,headers,`${state.activeStudy}-runs.csv`); }
async function importSnapshot(file) {
  if(!file) return;
  try { if(file.size>150*1024*1024) throw new Error('This file exceeds the 150 MB browser import limit.'); setInventory(JSON.parse(await file.text()),true);toast(`Imported ${number(state.studies.length)} sequencing studies from ${file.name}.`); }
  catch(error){notify(`Snapshot import failed: ${error.message}`,'error');}
}
async function importReviews(file) {
  if(!file) return;
  try {
    if(file.size>10*1024*1024) throw new Error('Review files must be smaller than 10 MB.');
    const data=JSON.parse(await file.text()); if(!Array.isArray(data.decisions)) throw new Error('The decisions array is missing.');
    const next={},allowed=new Set(['include','exclude','review']);
    for(const item of data.decisions) {
      if(!item||typeof item.study_id!=='string'||!allowed.has(item.decision)||typeof item.reason!=='string'||!item.reason.trim()) throw new Error('Every decision needs a study_id, an allowed decision and a non-empty reason.');
      const doi=normaliseDoi(item.doi),publication_dois=asArray(item.publication_dois).map(normaliseDoi).filter(Boolean);
      if(item.publication_verified&&!doi&&!publication_dois.length) throw new Error(`A verified publication DOI is missing for ${item.study_id}.`);
      next[item.study_id]={study_id:item.study_id,decision:item.decision,reason:item.reason.slice(0,8000),doi,publication_dois,publication_verified:item.publication_verified===true,group_id:String(item.group_id||'').slice(0,200),reviewer:String(item.reviewer||'').slice(0,150),reviewed_at:item.reviewed_at||new Date().toISOString()};
    }
    state.reviews={...state.reviews,...next};persistReviews();render();toast(`Imported ${number(Object.keys(next).length)} decisions. Matching local study decisions were replaced.`);
  } catch(error) { notify(`Decision import failed: ${error.message}`,'error'); }
}
function clearFilters() { ['#search','#country-filter','#marker-filter','#habitat-filter','#year-filter','#raw-filter','#decision-filter','#publication-filter'].forEach(id=>$(id).value='');state.page=1;render(); }
function handleAction(action) {
  if(action==='clear') clearFilters();
  if(action==='import') $('#snapshot-file').click();
  if(action==='export-reviews') exportReviews();
  if(action==='import-reviews') $('#reviews-file').click();
  if(action==='export-publications') exportPublications();
  if(action==='export-summary') exportSummary();
  if(action==='export-runs') exportRuns();
  if(action==='remove-review') removeReview();
  if(action==='export-inventory') {if(state.inventory)download(JSON.stringify(state.inventory),'fungal-its-inventory.json');else toast('No snapshot is loaded.');}
}
function bindEvents() {
  window.addEventListener('hashchange',()=>{state.page=1;render();});
  $('#refresh-button').addEventListener('click',loadSnapshot);
  $('#import-button').addEventListener('click',()=>$('#snapshot-file').click());
  $('#export-button').addEventListener('click',()=>state.view==='screening'?exportReviews():exportStudies());
  $('#snapshot-file').addEventListener('change',event=>{importSnapshot(event.target.files[0]);event.target.value='';});
  $('#reviews-file').addEventListener('change',event=>{importReviews(event.target.files[0]);event.target.value='';});
  $('#more-filters').addEventListener('click',()=>{const expanded=$('#more-filters').getAttribute('aria-expanded')==='true';$('#more-filters').setAttribute('aria-expanded',String(!expanded));$('#advanced-filters').hidden=expanded;});
  $('#clear-filters').addEventListener('click',clearFilters);
  $$('#filter-panel select').forEach(select=>select.addEventListener('change',()=>{if(select.id==='year-type-filter')populateYears();state.page=1;render();}));
  let searchTimer;$('#search').addEventListener('input',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{state.page=1;render();},180);});
  $('#close-dialog').addEventListener('click',()=>$('#study-dialog').close());
  $('#study-dialog').addEventListener('click',event=>{if(event.target===$('#study-dialog')){const r=event.target.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)event.target.close();}});
  document.addEventListener('click',event=>{
    const study=event.target.closest('[data-study]'); if(study&&study.tagName!=='FORM'){openStudy(study.dataset.study);return;}
    const action=event.target.closest('[data-action]');if(action){handleAction(action.dataset.action);return;}
    const page=event.target.closest('[data-page]');if(page){state.page+=page.dataset.page==='next'?1:-1;render();$('#view-content').scrollIntoView({block:'start',behavior:'smooth'});}
  });
  document.addEventListener('keydown',event=>{if((event.key==='Enter'||event.key===' ')&&event.target.matches('circle[data-study]')){event.preventDefault();openStudy(event.target.dataset.study);}});
  document.addEventListener('change',event=>{
    if(event.target.id==='sort-studies'){state.sort=event.target.value;state.page=1;render();}
    if(event.target.id==='report-dimension'){state.reportDimension=event.target.value;render();}
    if(event.target.id==='report-country'){state.reportCountry=event.target.value;render();}
  });
  document.addEventListener('input',event=>{if(event.target.closest('#review-form')&&typeof event.target.setCustomValidity==='function')event.target.setCustomValidity('');});
}
async function init() {
  state.reviews=getReviews();bindEvents();
  await Promise.allSettled([
    fetch('./config.json').then(response=>response.ok?response.json():{}).then(config=> {state.config=config||{};const url=safeURL(config.repository_url);if(url)$('#repository-link').href=url;}),
    fetch('./assets/north-america.geojson').then(response=>response.ok?response.json():null).then(map=>{state.map=map;})
  ]);
  await loadSnapshot();
}
init();
