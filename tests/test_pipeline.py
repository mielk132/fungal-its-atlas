import importlib.util,json,tempfile,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('pipeline',Path(__file__).parents[1]/'pipeline'/'build_inventory.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

def record(**kw):
 r={'library_strategy':'AMPLICON','library_source':'METAGENOMIC','experiment_title':'ITS2 fungal community','study_title':'Forest fungal communities','scientific_name':'soil metagenome','target_gene':'','library_construction_protocol':''};r.update(kw);return r

class ScreeningTests(unittest.TestCase):
 def test_country(self):
  self.assertEqual(p.normalized_country('USA: Alaska'),'United States');self.assertEqual(p.normalized_country('USA: Hawaii'),'United States');self.assertEqual(p.normalized_country('Mexico: Oaxaca'),'Mexico');self.assertIsNone(p.normalized_country('Panama'))
 def test_primer_not_region(self):
  self.assertEqual(p.marker_label('ITS1F / ITS2 primers'),'ITS1');self.assertEqual(p.marker_label('', 'fITS7 and ITS4 primers'),'ITS2');self.assertEqual(p.marker_label('', 'ITS1F-ITS4'),'Full ITS')
 def test_multiple_primer_pairs(self):
  self.assertIn('mixed',p.marker_label('', 'ITS1F/ITS2 and ITS3/ITS4'))
 def test_pronoun_its(self):
  screen,marker=p.classify(record(experiment_title='Rhizosphere and its fungal community',library_construction_protocol=''))
  self.assertEqual(marker,'Marker unresolved');self.assertEqual(screen['decision'],'review')
 def test_soil_not_fungal(self):
  screen,marker=p.classify(record(experiment_title='ITS2 amplicon',study_title='Soil sampling',scientific_name='soil metagenome'))
  self.assertEqual(screen['decision'],'review');self.assertEqual(marker,'ITS2')
 def test_mixed_study_not_propagated(self):
  screen,_=p.classify(record(experiment_title='16S bacterial V4',study_title='Bacteria and fungi 16S ITS2',target_gene='16S; ITS2'))
  self.assertEqual(screen['decision'],'exclude')
 def test_shotgun_excluded(self):
  self.assertEqual(p.classify(record(experiment_title='whole genome shotgun',library_strategy='WGS'))[0]['decision'],'exclude')
 def test_conflicting_label(self):
  self.assertEqual(p.classify(record(library_strategy='WGS'))[0]['decision'],'review')
 def test_plant_its(self):
  self.assertEqual(p.classify(record(experiment_title='Plant ITS2 barcoding',study_title='Plant diversity',scientific_name='Viridiplantae'))[0]['decision'],'exclude')
 def test_isolate(self):
  self.assertEqual(p.classify(record(experiment_title='Fungal ITS2 pure culture',study_title='strain barcodes',scientific_name='Fusarium oxysporum'))[0]['decision'],'exclude')
 def test_caps(self):
  self.assertEqual(p.classify(record(instrument_platform='CAPILLARY'))[0]['decision'],'exclude')
 def test_coordinates(self):
  self.assertEqual(p.coordinates({'lat':'nan','lon':'-80'}),(None,None));self.assertEqual(p.coordinates({'lat':'45.2','lon':'-93.1'}),(45.2,-93.1))
 def test_accessions(self):
  row=record(run_accession='SRR1',study_accession='PRJNA123',secondary_study_accession='SRP123',sample_accession='SAMN123',country='USA: Hawaii')
  r=p.normalize_run(row);self.assertEqual(r['bioprojects'],['PRJNA123']);self.assertEqual(r['sra_studies'],['SRP123']);self.assertEqual(r['biosample'],'SAMN123')
 def test_collection_interval_not_false_precision(self):
  r=p.normalize_run(record(run_accession='SRR1',study_accession='PRJNA1',sample_accession='SAMN1',country='USA',collection_date='2014/2017'))
  self.assertEqual(r['collection_years'],[]);self.assertEqual(r['collection_year_range'],['2014','2017'])
 def test_csv_formula(self):
  self.assertEqual(p.safe_csv('=HYPERLINK("bad")'),'\'=HYPERLINK("bad")');self.assertEqual(p.safe_csv(-93.1),'-93.1')

class DedupTests(unittest.TestCase):
 def study(self,sid,dois,verified):return {'id':sid,'publications':[{'doi':x,'verified':verified} for x in dois]}
 def test_normalized_doi(self):self.assertEqual(p.normalized_doi('https://doi.org/10.1000/ABC.'),'10.1000/abc')
 def test_unverified_no_merge(self):
  s=[self.study('A',['10.1000/test'],False),self.study('B',['10.1000/test'],False)];p.deduplicate(s);self.assertNotEqual(s[0]['dedup']['group_id'],s[1]['dedup']['group_id'])
 def test_single_verified_merges(self):
  s=[self.study('A',['10.1000/test'],True),self.study('B',['10.1000/test'],True)];p.deduplicate(s);self.assertEqual(s[0]['dedup']['group_id'],s[1]['dedup']['group_id'])
 def test_multidoi_not_transitive(self):
  s=[self.study('A',['10.1000/a'],True),self.study('B',['10.1000/a','10.1000/b'],True),self.study('C',['10.1000/b'],True)];p.deduplicate(s);self.assertEqual(len({x['dedup']['group_id'] for x in s}),3);self.assertEqual(s[1]['dedup']['status'],'ambiguous')
 def test_blank_review_not_accepted(self):
  s=[self.study('A',[],False)];s[0]['screening']={'reviewed':False}
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'review.json';f.write_text(json.dumps({'decisions':[{'study_id':'A','decision':'include','reason':''}]}));p.apply_reviews(s,f)
  self.assertFalse(s[0]['screening']['reviewed'])
 def test_multiple_doi_review_preserved(self):
  s=[self.study('A',[],False)];s[0]['screening']={}
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'review.json';f.write_text(json.dumps({'decisions':[{'study_id':'A','decision':'include','doi':'10.1000/a','publication_dois':['https://doi.org/10.1000/A','10.1000/b'],'publication_verified':True,'reason':'Checked papers'}]}));p.apply_reviews(s,f)
  p.deduplicate(s);self.assertEqual(len(s[0]['publications']),2);self.assertTrue(all(x['verified'] for x in s[0]['publications']));self.assertEqual(s[0]['dedup']['status'],'ambiguous')
 def test_editing_one_doi_preserves_other_verified_links(self):
  s=[self.study('A',[],False)];s[0]['screening']={}
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'review.json';f.write_text(json.dumps({'decisions':[{'study_id':'A','decision':'include','doi':'10.1000/a','publication_dois':['10.1000/a','10.1000/b'],'publication_verified':False,'reason':'Reconsidered a only'}]}));p.apply_reviews(s,f)
  flags={x['doi']:x['verified'] for x in s[0]['publications']};self.assertFalse(flags['10.1000/a']);self.assertTrue(flags['10.1000/b'])
 def test_review_import(self):
  s=[self.study('A',[],False)];s[0]['screening']={}
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'review.json';f.write_text(json.dumps({'decisions':[{'study_id':'A','decision':'include','doi':'10.1000/a','publication_verified':True,'reason':'Checked methods'}]}));p.apply_reviews(s,f)
  p.deduplicate(s);self.assertTrue(s[0]['screening']['reviewed']);self.assertEqual(s[0]['dedup']['status'],'reviewed')

if __name__=='__main__':unittest.main()
