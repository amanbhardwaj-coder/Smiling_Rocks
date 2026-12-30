import unittest
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed, rules
from test_inventory_reconcile import row

def stone(shape, pcs, carat):
    return dict(shape=shape,color='White',pcs=pcs,carat=carat,description=shape)

class Dec29Confirmations(unittest.TestCase):
    def test_reviewed_size_policy_only_applies_when_declared(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        cfg=rules([row(),row(base=b)])
        cfg['approved_option_policies']={a:{'ringsize':'6.0#7.0#8.0'},b:{'length':'16"#18"#20"'}}
        one=confirmed(base=a,columns='Metal, Ring Size')
        two=confirmed(base=b,columns='Metal, Length')
        d,report=build_from_items([one,two],rules=cfg)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertTrue(d.loc[d['Stock Number'].str.startswith(a),'Available Ring Size'].eq('6.0#7.0#8.0').all())
        self.assertTrue(d.loc[d['Stock Number'].str.startswith(b),'Available Config Field 7'].eq('16"#18"#20"').all())
        one['instructions']['columns']='Metal'
        d,_=build_from_items([one],rules=cfg)
        self.assertTrue(d['Available Ring Size'].eq('').all())

    def test_two_stone_shape_override_uses_source_and_distinguishes_designs(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        profiles=[row(base=x) for x in [a,b]]
        for p,c in zip(profiles,['1.58','3.01']):
            p.update({'Shape':'Pear','Center Carat Weight':c})
        cfg=rules(profiles)
        cfg['approved_source_shapes']={a:'Round',b:'Oval'}
        items=[confirmed(base=x,members=[a,b],columns='Metal, Shape',sides=[stone('Pear',1,1),stone(s,1,0.5)]) for x,s in [(a,'Round'),(b,'Oval')]]
        d,report=build_from_items(items,rules=cfg)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d['Shape']),{'Round','Oval'})
        self.assertEqual(set(d['Supported Shape Variations']),{'Oval#Round'})
        self.assertEqual(set(d['Available Center Carat Weight']),{''})
        self.assertEqual(set(d['Center Carat Weight']),{'1.58','3.01'})

    def test_reviewed_single_piece_center_moves_only_one_stone(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        profiles=[row(base=x) for x in [a,b]]
        for p in profiles:p.update({'Shape':'Round','Center Carat Weight':'','Center Color':'','Center Clarity':'','Side Carat Weight':'0.6'})
        cfg=rules(profiles);cfg['approved_single_piece_centers']=[a,b]
        items=[confirmed(base=x,members=[a,b],columns='Metal, Shape, Center Carat Weight',sides=[stone('Round',32,0.19),stone('Marquise',1,c)]) for x,c in [(a,0.217),(b,0.387)]]
        d,report=build_from_items(items,rules=cfg)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d['Shape']),{'Marquise'})
        self.assertEqual(set(d['Center Carat Weight']),{'0.217','0.387'})
        self.assertEqual(set(d['Side Carat Weight']),{'0.19'})
        self.assertEqual(set(d['Available Center Carat Weight']),{'0.217#0.387'})
        self.assertEqual(set(d['Supported Shape Variations']),{''})
        self.assertEqual(set(d['Center Clarity']),{'VS'})

    def test_overrides_fail_closed_on_changed_source_shape(self):
        cfg=rules([row()]);cfg['approved_source_shapes']={'SRR-90001WHT':'Oval'}
        d,report=build_from_items([confirmed(columns='Metal, Shape',sides=[stone('Round',1,0.5)])],rules=cfg)
        self.assertFalse(report['summary']['publish_ready'])
        self.assertIn('approved_source_shape_unresolved',set(report['issues']['issue']))
