import unittest
from workbook_inventory import build_from_items, stone_fingerprint
from test_workbook_inventory import confirmed,rules
from test_inventory_reconcile import row
from test_dec29_confirmations import stone

class ReviewedGroupRepairs(unittest.TestCase):
    def test_split_approved_members_only_preserves_other_children(self):
        a,b,c='SRR-90001WHT','SRR-90002WHT','SRR-90003WHT'
        members=[a,b,c]
        items=[confirmed(base=x,members=members,columns='Metal, Shape',sides=[stone('Round',1,.5)]) for x in members]
        profiles=[row(base=x) for x in members]
        cfg=rules(profiles);cfg['approved_group_splits']=[{'members':members,'standalone':[b,c]}]
        d,report=build_from_items(items,rules=cfg)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(d['Master Stock'].nunique(),3)
        self.assertEqual(len(d),3)
        self.assertTrue(all(x.split('-14K')[0]==y.split('-14K')[0] for x,y in zip(d['Stock Number'],d['Master Stock'])))
    def test_reviewed_specific_center_distinguishes_two_one_piece_lines(self):
        a='SRR-90001WHT'
        i=confirmed(base=a,columns='Metal, Center Carat Weight',sides=[stone('Round',1,.53),stone('Round',1,.03),stone('Round',7,.204)])
        cfg=rules([row()]);cfg['approved_center_stone_matches']={a:{'shape':'Round','carat':'0.53','fingerprints':[stone_fingerprint(i)]}}
        d,report=build_from_items([i],rules=cfg)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d['Center Carat Weight']),{'0.53'})
        self.assertEqual(set(d['Side Carat Weight']),{'0.234'})
    def test_mixed_selector_requires_actual_multiple_shapes(self):
        a='SRR-90001WHT'
        cfg=rules([row()]);cfg['approved_source_shapes']={a:'Mixed'}
        i=confirmed(columns='Metal, Shape',sides=[stone('Round',1,.5),stone('Emerald',1,.5)])
        d,report=build_from_items([i],rules=cfg)
        self.assertTrue(report['summary']['publish_ready']);self.assertEqual(set(d['Shape']),{'Mixed'})
        i['sides']=[stone('Round',1,.5)]
        d,report=build_from_items([i],rules=cfg)
        self.assertFalse(report['summary']['publish_ready'])
