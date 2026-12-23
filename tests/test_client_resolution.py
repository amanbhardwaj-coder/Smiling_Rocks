import unittest
from copy import deepcopy
import app
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed,rules
import test_workbook_inventory
from test_inventory_reconcile import row

class ClientResolutionTests(unittest.TestCase):
    def test_new_stone_codes_recognized(self):
        expected={'BKSR':'Black','PERL':'Pearl','VLSR':'Violet','ORSR':'Orange','MLCT':'Malachite','BKOX':'Black Onyx','SHEL':'Shell','PKSL':'Pink Shell','TRQS':'Turquoise','GSSR':'Green','OSSR':'Orange','PSSR':'Pink','YSSR':'Yellow','BLCK':'Black','DBSR':'Dark Brown','CTRN':'Citrine','FVYL':'Fancy Vivid Yellow'}
        for key,value in expected.items():
            self.assertEqual(app.COLOR_MAP.get(key),value,key)
    def test_first_duplicate_price_wins(self):
        a=confirmed(dc=120);b=deepcopy(a);b['dc']=150
        result,report=build_from_items([a,b],rules=rules([row()]))
        self.assertEqual(list(result['Total Price']),['120'])
        self.assertTrue(report['summary']['publish_ready'])
        self.assertIn('duplicate_client_item_first_used',set(report['issues']['issue']))
    def test_first_group_claims_style_once(self):
        a,b,c='SRR-90001WHT','SRR-90002WHT','SRR-90003WHT'
        source=[confirmed(base=a,members=[a,b]),confirmed(base=b,members=[b,c]),confirmed(base=c,members=[b,c])]
        result,report=build_from_items(source,rules=rules([row(base=x) for x in [a,b,c]]))
        masters=result.set_index('Stock Number')['Master Stock'].to_dict()
        self.assertEqual(masters,{a+'-14KW':a+'-14KW',b+'-14KW':a+'-14KW',c+'-14KW':c+'-14KW'})
        self.assertTrue(report['summary']['publish_ready'])
    def test_metal_lists_per_karat_and_default(self):
        make=test_workbook_inventory.ClientColorTests().explicit
        source=[make('White',color='Y'),make('Rose',purity='18K',color='Y')]
        result,report=build_from_items(source,rules=rules([row(color='Y')]))
        self.assertEqual(set(result["Stock Number"]),{"SRR-90001WHT-14KW","SRR-90001WHT-14KY","SRR-90001WHT-18KR","SRR-90001WHT-18KY"})
        self.assertEqual(set(result['Master Stock']),{'SRR-90001WHT-14KY'})
        self.assertTrue(report['summary']['publish_ready'])

    def test_first_saved_profile_wins_for_duplicate_sku(self):
        a=row();b=dict(a,**{'Description':'Different duplicate'})
        config=rules([a]);config['profiles'][a['Stock Number']]=[a,b]
        result,report=build_from_items([confirmed()],rules=config)
        self.assertEqual(list(result['Description']),[a['Description']])
        self.assertTrue(report['summary']['publish_ready'])
        self.assertIn('duplicate_saved_profile_first_used',set(report['issues']['issue']))

    def test_single_style_flag_can_be_derived_from_offered_colors(self):
        a=confirmed(columns='')
        a['instructions'].update(variation='')
        result,report=build_from_items([a],rules=rules([row()]))
        self.assertEqual(len(result),1)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertIn('variation_flag_reconciled',set(report['issues']['issue']))

    def test_newly_recognized_codes_preserve_reviewed_fingerprint_and_details(self):
        from workbook_inventory import stone_fingerprint
        a=confirmed(total_dia=.5,sides=[dict(shape='Round',color='',pcs=1,carat=.5,description='RND - PERL - 00A')],
                    unrecognized_stones=[dict(description='RND - PERL - 00A',pcs=1,carat=.5,issue='unrecognized_color')])
        config=rules([row()]);config['approved_stone_fingerprints']={a['base']:[stone_fingerprint(a)]}
        b=deepcopy(a);b['sides'][0]['color']='Pearl';b['unrecognized_stones']=[]
        self.assertEqual(stone_fingerprint(a),stone_fingerprint(b))
        for item in (a,b):
            result,report=build_from_items([item],rules=config)
            self.assertTrue(report['summary']['publish_ready'])
            self.assertIn('Pearl',result.iloc[0]['Comments'])

    def test_fancy_jazz_new_style_uses_established_live_taxonomy(self):
        result=app.resolve_classification({'base':'SRR-99999WHT','remark':'FANCY JAZZ','source_style':'FANCY JAZZ'},'Fashion Collections')
        self.assertEqual(result,('Fancy Jazz','Fancy Jazz','Fashion','Fashion,Fancy Jazz',''))

    def test_missing_metadata_from_unambiguous_live_profile(self):
        a=confirmed(columns='')
        a['instructions'].update(collection='',style='',variation='',styles='')
        result,report=build_from_items([a],rules=rules([row()]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(len(result),1)
        self.assertEqual(result.iloc[0]['Config Field 13'],'Flora')

    def test_declared_carat_weight_fills_blank_and_non_selector_shape_stays_detail(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        r1=row();r1.update(Weight='0.50',Shape='Round')
        r2=row(base=b);r2.update(Weight='0.75',Shape='Oval')
        source=[confirmed(base=x,members=[a,b],columns='Metal, Carat Weight') for x in (a,b)]
        result,report=build_from_items(source,rules=rules([r1,r2]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Config field 11']),{'0.50','0.75'})
        self.assertEqual(set(result['Available Config field 11']),{'0.50#0.75'})
        self.assertTrue(result['Supported Shape Variations'].eq('').all())

    def test_distinct_styles_with_same_selectable_options_are_not_dropped(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        source=[confirmed(base=x,members=[a,b],columns='Metal') for x in (a,b)]
        result,report=build_from_items(source,rules=rules([row(),row(base=b)]))
        self.assertEqual(len(result),2)
        self.assertIn('duplicate_variation_selection',set(report['issues']['issue']))
        self.assertTrue(report['summary']['publish_ready'])
