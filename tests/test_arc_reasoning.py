"""Only synthetic grids. No dataset access."""
import copy
import unittest

from arc_reasoning import solve


class RuleTests(unittest.TestCase):
    def check(self,examples,query,expected):
        train=[{'input':x,'output':y} for x,y in examples]
        original=copy.deepcopy((train,query))
        self.assertEqual(solve(train,query),expected)
        self.assertEqual(original,(train,query))

    def test_mirror(self):
        self.check([([[0,1,2],[3,0,0]],[[2,1,0],[0,0,3]])],
                   [[3,4],[1,0]],[[4,3],[0,1]])

    def test_recolor(self):
        self.check([([[0,1],[0,0]],[[0,9],[0,0]]),
                    ([[1,1,0]],[[9,9,0]])],[[1],[0]],[[9],[0]])

    def test_object_extraction(self):
        self.check([([[0,0,0,0],[3,3,0,0],[0,3,0,0]],[[3,3],[0,3]])],
                   [[0,0,0],[0,2,2],[0,2,2]],[[2,2],[2,2]])

    def test_scale(self):
        self.check([([[1,3]],[[1,1,3,3],[1,1,3,3]])],
                   [[2],[5]],[[2,2],[2,2],[5,5],[5,5]])

    def test_mosaic(self):
        self.check([([[1,2],[3,4]],[[1,2,2,1],[3,4,4,3]])],
                   [[5,0],[0,6]],[[5,0,0,5],[0,6,6,0]])

    def test_tile_substitution(self):
        self.check([([[1,2]],[[4,5,3,6],[8,3,0,2]])],[[2,1]],[[3,6,4,5],[0,2,8,3]])

    def test_hole(self):
        self.check([([[0,1,1,1],[0,1,0,1],[0,1,1,1]],[[0,1,1,1],[0,1,8,1],[0,1,1,1]])],
                   [[5,5,5,5],[5,0,0,5],[5,5,5,5]],[[5,5,5,5],[5,8,8,5],[5,5,5,5]])

    def test_boolean_panels(self):
        self.check([([[1,0,0,1],[1,0,1,0]],[[8,8],[0,0]]),
                    ([[1,1,1,0],[0,0,0,1]],[[0,8],[0,8]]),
                    ([[1,1,1,0],[1,1,0,1]],[[0,8],[8,0]])],
                   [[0,1,1,1],[0,0,0,0]],[[8,0],[0,0]])

    def test_contradictory_examples(self):
        self.check([([[1]],[[2]]),([[1]],[[3]])],[[1]],None)

    def test_invalid_data(self):
        for bad in ([],[[True]],[[10]],[[-1]],[[0.5]],[[0],[0,1]],[[1]*31],[[0]]*31):
            with self.assertRaises(ValueError):
                solve([{'input':[[0]],'output':[[0]]}],bad)
        with self.assertRaises(ValueError):
            solve([{'input':[[0]],'output':[[0]],'test':[[1]]}],[[0]])

    def test_diagonal_bridge(self):
        self.check([([[1,0,0],[0,0,0],[0,0,1]],[[1,0,0],[0,7,0],[0,0,1]]),
                    ([[0,0,0,3],[0,0,0,0],[0,0,0,0],[3,0,0,0]],[[0,0,0,3],[0,0,7,0],[0,7,0,0],[3,0,0,0]])],
                   [[2,0,0,0,0],[0,0,0,0,0],[0,0,2,0,0]],[[2,0,0,0,0],[0,7,0,0,0],[0,0,2,0,0]])

    def test_extension(self):
        self.check([([[0,5,0],[2,0,0]],[[0,5,5],[2,2,2]]),
                    ([[0,0,4,0],[0,0,0,0]],[[0,0,4,4],[0,0,0,0]])],
                   [[0,9,0,8,0]],[[0,9,9,8,8]])

    def test_period(self):
        self.check([([[1,0,1,2,1,2]],[[1,2,1,2,1,2]]),
                    ([[4,3,0,3,4,3]],[[4,3,4,3,4,3]])],
                   [[8,9,8,9,0,9]],[[8,9,8,9,8,9]])

    def test_palette(self):
        self.check([([[1,1,3,2,2,2]],[[2,1,3]]),([[5,5,5],[1,8,8]],[[5,8,1]])],
                   [[2,3,2,1],[2,3,3,3]],[[3,2,1]])

    def test_cell_mode(self):
        self.check([([[1,1,9,0,2],[0,1,9,2,2],[9,9,9,9,9],[3,3,9,4,4],[3,0,9,0,4]],[[1,2],[3,4]]),
                    ([[0,4,9,1,0],[4,4,9,1,1]],[[4,1]])],
                   [[5,0,9,6,6],[5,5,9,6,0]],[[5,6]])

    def test_object_size(self):
        self.check([([[5,5,0,5,0,5,5]],[[2,2,0,3,0,2,2]]),
                    ([[4,0,4,4,0,4]],[[3,0,2,2,0,3]])],
                   [[1,0,1],[1,0,0]],[[2,0,3],[2,0,0]])

    def test_reflect_with_shared_edge(self):
        self.check([([[1,9,3],[0,0,4]],[[1,9,3,9,1],[0,0,4,0,0]]),
                    ([[5,6]],[[5,6,5]])],[[4,0,7,8]],[[4,0,7,8,7,0,4]])

    def test_learned_relation(self):
        import time
        import numpy as np
        from arc_reasoning import _induce
        examples=[]
        for c in (3,4,5):
            x=np.zeros((7,8),dtype=int)
            x[1:4,c]=1
            y=x.copy()
            y[1:4,:c]=8
            examples.append((x,y))
        test=np.zeros((6,6),dtype=int)
        test[1:3,2]=1
        answer=test.copy()
        answer[1:3,:2]=8
        self.assertEqual(_induce(examples,test,time.monotonic()+2),answer.tolist())
