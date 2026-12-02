import hashlib, json, tempfile, unittest
from pathlib import Path
import prepare

def blob(b):
    return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()

SERVER = b'''from pathlib import Path\nSTATIC = Path(__file__).with_name("static")\nclass Handler:\n    def do_GET(self):\n        if path.path == "/api/status":\n            pass\n        elif path.path == "/api/goals/current":\n            pass\n'''

class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root/'input'; self.src.mkdir()
        (self.src/'interface').mkdir()
        (self.src/'interface/server.py').write_bytes(SERVER)
        (self.src/'components.json').write_bytes(b'{"components":[{"name":"example","state":"MIRRORED"}]}\n')
        self.expected = {k:blob((self.src/k).read_bytes()) for k in ('interface/server.py','components.json')}
        self.out = self.root/'stage'
    def tearDown(self): self.tmp.cleanup()
    def test_exact_inputs_stage_and_preserve_original(self):
        receipt = prepare.stage(self.src,self.out,self.expected)
        self.assertEqual((self.src/'interface/server.py').read_bytes(),SERVER)
        text=(self.out/'interface/server.py').read_text()
        self.assertIn('elif path.path == "/api/ecosystem":',text)
        self.assertIn('if not self._session_ok():',text)
        self.assertIn('elif path.path == "/api/goals/current":',text)
        self.assertEqual(receipt['inputs']['interface/server.py']['git_blob'],self.expected['interface/server.py'])
        self.assertTrue((self.out/'codec_launcher.py').is_file())
    def test_modified_input_refused_before_output(self):
        (self.src/'interface/server.py').write_bytes(SERVER+b'# changed\n')
        with self.assertRaises(ValueError): prepare.stage(self.src,self.out,self.expected)
        self.assertFalse(self.out.exists())
    def test_symlink_input_refused(self):
        p=self.src/'components.json'; data=p.read_bytes(); p.unlink(); (self.root/'external').write_bytes(data); p.symlink_to(self.root/'external')
        with self.assertRaises(ValueError): prepare.stage(self.src,self.out,self.expected)
        self.assertFalse(self.out.exists())
    def test_existing_destination_refused(self):
        self.out.mkdir(); (self.out/'keep').write_text('keep')
        with self.assertRaises(ValueError): prepare.stage(self.src,self.out,self.expected)
        self.assertEqual((self.out/'keep').read_text(),'keep')
    def test_ambiguous_patch_refused(self):
        b=SERVER+SERVER; (self.src/'interface/server.py').write_bytes(b);self.expected['interface/server.py']=blob(b)
        with self.assertRaises(ValueError): prepare.stage(self.src,self.out,self.expected)
        self.assertFalse(self.out.exists())

if __name__=='__main__': unittest.main()
