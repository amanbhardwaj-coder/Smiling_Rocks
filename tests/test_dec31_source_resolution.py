import unittest
import source_resolution as r


def stone(shape, color, pcs, carat):
    return dict(shape=shape, color=color, pcs=float(pcs), carat=carat, description='')


def item(sides, total, **extra):
    return dict(dict(centers=[], sides=sides, unrecognized_stones=[], total_dia=total), **extra)


class SourceResolutionTests(unittest.TestCase):
    def test_single_main_stone_is_center(self):
        i = item([stone('Marquise', 'White', 1, 2.0), stone('Round', 'White', 22, .168)], 2.168)
        self.assertEqual(r.dominant_center(i)['shape'], 'Marquise')

    def test_no_center_when_ambiguous_or_incomplete(self):
        self.assertIsNone(r.dominant_center(item([stone('Oval', 'White', 1, .2), stone('Emerald', 'White', 1, .67)], .87)))
        self.assertIsNone(r.dominant_center(item([stone('Oval', 'White', 1, 2.0)], 3.0)))
        self.assertIsNone(r.dominant_center(item([stone('Round', 'White', 1, .5), stone('Pear', 'White', 2, 2.0)], 2.5)))

    def test_pearls_are_not_part_of_total(self):
        i = item([stone('Round', 'White', 10, 1.12), stone('Round', 'Pearl', 51, 207.68)], 1.12)
        self.assertTrue(r.source_is_complete(i))

    def test_saved_details_comparison(self):
        i = item([stone('Round', 'White', 2, .2), stone('Round', 'White', 2, .36), stone('Cushion', 'White', 3, 3.55)], 4.11)
        good = {'Comments': '4 Pcs | 0.56 ct | Round White (E-F/VS)\n3 Pcs | 3.55 ct | Cushion White (E-F/VS)'}
        self.assertTrue(r.saved_details_match(i, good))
        self.assertFalse(r.saved_details_match(i, {'Comments': good['Comments'].replace('3 Pcs', '2 Pcs')}))
        self.assertFalse(r.saved_details_match(i, {'Comments': ''}))

    def test_option_range_needs_near_uniform_inventory(self):
        same = {str(n): [{'Available Config Field 7': '16"#18"'}] for n in range(30)}
        self.assertEqual(r.standard_option_policies(same), {'length': '16"#18"'})
        mixed = dict(same, **{'x' + str(n): [{'Available Config Field 7': '14"'}] for n in range(5)})
        self.assertEqual(r.standard_option_policies(mixed), {})

    def test_spelling(self):
        known = ['metal', 'shape', 'length']
        self.assertEqual(r.correct_dimension('shpae', known), 'shape')
        self.assertEqual(r.correct_dimension('enamel', known), 'enamel')

    def test_membership_recovery_uses_evidence_only(self):
        def row(styles, base, sheet='14K'):
            return dict(base=base, sheet=sheet, instructions=dict(styles=styles, columns='metal'))
        selected = {('A', '14K'): row('X,Y', 'A'), ('A', '18K'): row('A,B', 'A', '18K'),
                    ('C', '14K'): row('X', 'C'), ('D', '14K'): row('D,C', 'D'), ('E', '14K'): row('X', 'E')}
        found = {k: v['styles'] for k, v, _ in r.recover_membership(selected)}
        self.assertEqual(found, {('A', '14K'): 'A,B', ('C', '14K'): 'D,C'})


if __name__ == '__main__':
    unittest.main()
