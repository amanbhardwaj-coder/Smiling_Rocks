import unittest
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed,rules
from test_inventory_reconcile import row

class FinalCatalogueReviewTests(unittest.TestCase):
    def test_scalar_carat_list_resolved_using_verified_weight(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        rr=[row(base=a),row(base=b)]
        rr[0].update({'Weight':'0.50','Config field 11':'0.5#1'})
        rr[1].update({'Weight':'1','Config field 11':'1'})
        items=[confirmed(base=x,members=[a,b],columns='Metal, Carat Weight') for x in (a,b)]
        d,report=build_from_items(items,rules=rules(rr))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d['Config field 11']),{'0.5','1'})
        self.assertEqual(set(d['Available Config field 11']),{'0.5#1'})

    def test_unresolvable_scalar_list_blocks_publish(self):
        r=row();r.update({'Weight':'0.7','Config field 11':'0.5#1'})
        d,report=build_from_items([confirmed(columns='Metal, Carat Weight')],rules=rules([r]))
        self.assertFalse(report['summary']['publish_ready'])
        self.assertIn('invalid_scalar_carat',set(report['issues']['issue']))

    def test_legacy_taxonomy_spelling_normalizes_profiles(self):
        r=row();r.update({'Jewelry Style':'TEMTATION OF EVE','Config Field 13':'TEMTATION OF EVE','Config Field 14':'Fashion','Tags':'Fashion,TEMTATION OF EVE'})
        x=confirmed();x['instructions']['style']='TEMTATION OF EVE'
        p=rules([r]);p['source_labels'][x['base']]=['TEMTATION OF EVE']
        d,report=build_from_items([x],rules=p)
        self.assertEqual(d.iloc[0]['Jewelry Style'],'Temptation Of Eve')
        self.assertEqual(d.iloc[0]['Tags'],'Fashion,Temptation Of Eve')

    def test_same_style_taxonomy_conflict_is_flagged(self):
        a,b=row(),row(color='Y')
        b['Config Field 14']='Flora'
        x=confirmed();x['available_metals_present']=True;x['instructions']['available_metals']='White, Yellow'
        d,report=build_from_items([x],rules=rules([a,b]))
        self.assertFalse(report['summary']['publish_ready'])
        self.assertIn('inconsistent_style_taxonomy',set(report['issues']['issue']))

    def test_duplicate_profile_recovers_unique_valid_barcode(self):
        a=row();b=dict(a,**{'barcode No':'001234567890'})
        p=rules([a]);p['profiles'][a['Stock Number']].append(b)
        d,report=build_from_items([confirmed()],rules=p)
        self.assertEqual(d.iloc[0]['barcode No'],'001234567890')
        self.assertTrue(report['summary']['publish_ready'])
