"""Fast 04F topology and provenance regressions, plus one optional CGNS integration test."""
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/'mesh-replay/scripts'
sys.path.insert(0,str(SCRIPTS))
import jetfoil_04f as jf
from jetfoil_omesh import march_wall, turn
from runtime import quality_metrics


class JetfoilTests(unittest.TestCase):
    def setUp(self):
        self.r = np.linspace(.0625,.125,7)
        t = np.linspace(0,2*np.pi,27)[:,None]
        # A blade lying across the angular branch cut.
        a = np.pi+0.003*np.cos(t)/self.r
        self.wall = np.stack([self.r*np.sin(a),np.broadcast_to(.005*np.sin(t),a.shape),
                              self.r*np.cos(a)],axis=-1)
        self.wall[-1]=self.wall[0]

    def test_seam_and_tip(self):
        v = march_wall(self.wall,self.r,layers=5)
        np.testing.assert_array_equal(v[-1],v[0])
        np.testing.assert_array_equal(v[:,:,0],self.wall)
        r = np.hypot(v[...,0],v[...,2])
        np.testing.assert_allclose(r,np.broadcast_to(self.r[:,None],r.shape),atol=1.e-14)
        self.assertGreater(quality_metrics(v)['min_scaled_jacobian'],0)

    def test_invalid_skin(self):
        for w in (self.wall[:-1],self.wall[::-1],self.wall*1.02):
            with self.assertRaises(ValueError):
                march_wall(w,self.r)

    def test_rotation(self):
        np.testing.assert_allclose(turn(np.array([[0.,2.,1.]]),-np.pi/2),[[-1,2,0]],atol=1.e-15)

    def test_reciprocal_interface(self):
        xyz=np.stack(np.meshgrid(range(2),range(3),range(4),indexing='ij'),axis=-1).astype(float)
        dst=xyz[::-1].copy()
        one=np.array([[1,1],[1,3],[1,4]])
        other=np.array([[2,2],[1,3],[1,4]])
        def block(x,name,a,b):
            link=SimpleNamespace(donorName=name,ptRange=a,donorRange=b,transform=np.array([-1,2,3]))
            return SimpleNamespace(coords=x,B2Bs=[link])
        blocks=dict(a=block(xyz,'b',one,other),b=block(dst,'a',other,one))
        self.assertEqual(jf.interfaces(blocks),0.)
        dst[-1,1,2,0]+=.001
        with self.assertRaisesRegex(ValueError,'Nonmatching'):
            jf.interfaces(blocks)
        blocks['b'].B2Bs.clear()
        with self.assertRaisesRegex(ValueError,'reciprocal'):
            jf.interfaces(blocks)

    def test_input_contract(self):
        names=list(jf.inputs())
        self.assertEqual(len(names),98)
        self.assertEqual(len(set(names)),98)
        self.assertTrue(all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in names))
        self.assertEqual((ROOT/'examples/installed/replay.py').read_bytes(),
                         (SCRIPTS/'jetfoil_replay.py').read_bytes())
        with tempfile.TemporaryDirectory() as temp:
            work=Path(temp)
            archive=work/'bad.zip'
            with ZipFile(archive,'w') as z:
                z.writestr('../unexpected','bad archive')
            with self.assertRaisesRegex(ValueError,'Unexpected archive'):
                jf.install(work/'new',archive)
            self.assertFalse((work/'new/run').exists())
            self.assertFalse((work/'unexpected').exists())
            (work/'new/run').mkdir()
            with self.assertRaisesRegex(ValueError,'already contains'):
                jf.install(work/'new',archive)

    def test_last_pass(self):
        log="'nearWallDist': 0.002,\nTotal number of orphans: 15\nTotal number of orphans: 0"
        jf.last_pass(log)
        for bad in (log+'7',log.replace('0.002','0.020'),''):
            with self.assertRaises(ValueError):
                jf.last_pass(bad)

    def test_routes(self):
        for name in ('jetfoil','installed'):
            cmd=[str(ROOT/'mesh'),name]
            self.assertIn('--release',subprocess.check_output(cmd+['--help'],text=True))
            self.assertIn('--frames',subprocess.check_output(cmd+['--preview','--help'],text=True))

    @unittest.skipUnless(find_spec('cgnsutilities') and (ROOT/'examples/installed/run'/jf.CGNS).is_file(),
                         'requires MACH and local 04F release')
    def test_mach_import(self):
        result=jf.check(ROOT/'examples/installed/run')
        self.assertEqual(result['cells'],19_633_626)
        self.assertEqual(result['bc_count'],3063)
        self.assertEqual(result['max_interface_error_m'],0.)
        self.assertEqual(result['recorded_gates']['positions'],40)
        self.assertAlmostEqual(result['min_scaled_jacobian'],.22705968,7)
        self.assertEqual(len(result['rotor_blocks']),46)
        self.assertTrue(result['overset_assembly_pending'])


if __name__ == '__main__':
    unittest.main()
