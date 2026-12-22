import io
import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from openpyxl import Workbook
import app
from saved_inventory_rules import load_rules
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed,rules
from test_inventory_reconcile import row

class ReviewedRuleTests(unittest.TestCase):
    def test_semantic_duplicate_labels_use_known_profile_without_dropping_prices(self):
        a=confirmed();b=deepcopy(a);a['instructions']['style']='OLD LABEL';b['instructions']['style']='Flora'
        config=rules([row()]);config['source_labels']={a['base']:['OLD LABEL','Flora']}
        result,report=build_from_items([a,b],rules=config)
        self.assertEqual(len(result),1)
        self.assertNotIn('conflicting_client_item',set(report['issues']['issue']))
        b['dc']=111
        _,report=build_from_items([a,b],rules=config)
        self.assertIn('duplicate_client_item_first_used',set(report['issues']['issue']))

    def test_declared_fields_follow_hierarchy_without_inventing_dimensions(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        ra=row();rb=row(base=b);ra['Shape']='Round';rb['Shape']='Oval'
        source=[confirmed(base=x,members=[a,b],columns='Shape, Metal') for x in [a,b]]
        result,report=build_from_items(source,rules=rules([ra,rb,dict(ra,**{'Stock Number':a+'-14KY','Metal':'14K Yellow Gold'}),dict(rb,**{'Stock Number':b+'-14KY','Metal':'14K Yellow Gold'})]))
        self.assertEqual(report['master_trace'].iloc[0]['variation_columns'],'metal,shape')
        self.assertTrue(result['Available Center Carat Weight'].eq('').all())

    def test_confirmed_fallback_is_gated_by_current_instruction_fingerprint(self):
        from workbook_inventory import instruction_fingerprint
        source=confirmed();source['instructions'].update(variation='',columns='')
        config=rules([row()]);config['confirmed_instruction_fallbacks']={source['base']:[{
            'fingerprint':instruction_fingerprint(source['instructions']),
            'values':{'variation':'Yes','columns':'Metal'}}]}
        result,report=build_from_items([source],rules=config)
        self.assertEqual(len(result),1)
        self.assertIn('approved_instruction_fallback',set(report['issues']['issue']))
        changed=deepcopy(source);changed['instructions']['styles']='SRR-90002WHT'
        _,report=build_from_items([changed],rules=config)
        self.assertIn('group_does_not_include_current_style',set(report['issues']['issue']))

    def test_known_stone_codes_use_approved_profile_but_new_codes_remain_blocked(self):
        from workbook_inventory import stone_fingerprint
        source=confirmed(unrecognized_stones=[{'description':'RND - PERL - 00','pcs':1,'carat':.5}])
        config=rules([row()]);config['approved_stone_fingerprints']={source['base']:[stone_fingerprint(source)]}
        _,report=build_from_items([source],rules=config)
        self.assertNotIn('unrecognized_source_stone',set(report['issues']['issue']))
        source['unrecognized_stones'][0]['description']='NEWCODE'
        _,report=build_from_items([source],rules=config)
        self.assertIn('unrecognized_source_stone',set(report['issues']['issue']))

    def test_rules_can_be_embedded_without_altering_client_values(self):
        from saved_inventory_rules import embed_rules
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'client.xlsx';dest=Path(folder)/'master.xlsx'
            w=Workbook();w.active.title='14K';w.active['A1']='client value';w.save(source)
            expected=rules([row()]);embed_rules(source,dest,expected)
            self.assertEqual(load_rules([dest]),expected)
            from openpyxl import load_workbook
            out=load_workbook(dest,read_only=True)
            self.assertEqual(out['14K']['A1'].value,'client value')
            self.assertEqual(out['_VDB_Rules'].sheet_state,'veryHidden');out.close()

class ApprovedClassificationTests(unittest.TestCase):
    def test_only_exact_reviewed_source_classification_can_preserve_live_taxonomy(self):
        from workbook_inventory import classification_fingerprint,_canonical_instructions
        source=confirmed();source['instructions']['collection']='Essential'
        profile=row();config=rules([profile]);config['source_labels']={source['base']:['Flora']}
        raw=_canonical_instructions(source['instructions'],source['base'],config,[profile])
        config['approved_classification_inputs']={source['base']:[classification_fingerprint(raw)]}
        result,report=build_from_items([source],rules=config)
        self.assertNotIn('unresolved_collection_style',set(report['issues']['issue']))
        self.assertEqual(result.iloc[0]['Config Field 13'],'Flora')
        source['instructions']['style']='NEW DESIGN'
        _,report=build_from_items([source],rules=config)
        self.assertIn('unresolved_collection_style',set(report['issues']['issue']))

class GroupHoldTests(unittest.TestCase):
    def test_invalid_first_record_cannot_be_treated_as_a_missing_future_style(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        source=[confirmed(base=a,members=[a,b]),confirmed(base=b,members=[a,b],dc=0),confirmed(base=b,members=[a,b],dc=123)]
        result,report=build_from_items(source,rules=rules([row(),row(base=b)]))
        self.assertTrue(result.empty)
        self.assertIn('invalid_client_prices',set(report['issues']['issue']))

class ChangedStoneProfileTests(unittest.TestCase):
    def test_changed_known_stone_data_requires_review_before_using_old_profile(self):
        from workbook_inventory import stone_fingerprint
        source=confirmed();config=rules([row()]);config['approved_stone_fingerprints']={source['base']:[stone_fingerprint(source)]}
        source['total_dia']=.6
        result,report=build_from_items([source],rules=config)
        self.assertTrue(result.empty)
        self.assertIn('source_stone_data_changed',set(report['issues']['issue']))
