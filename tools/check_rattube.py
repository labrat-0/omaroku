#!/usr/bin/env python3
"""Check updater identity, untrusted versions and private terminal arguments."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
spec=importlib.util.spec_from_file_location('rattube',Path(__file__).resolve().parents[1]/'bin/rattube.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
TARGET=('kickmistie',('10.10.10.98','KickMistie','55R8BX'))
INFO=ET.fromstring('<device-info><user-device-name>KickMistie</user-device-name><model-name>55R8BX</model-name></device-info>')
class UpdaterTests(unittest.TestCase):
 def test_identity_checked_before_apps(self):
  with patch.object(r,'read_xml',return_value=ET.fromstring('<device-info><user-device-name>Another TV</user-device-name></device-info>')) as read:
   self.assertEqual(r.probe(TARGET)['error'],'wrong_device');self.assertEqual(read.call_count,1)
 def test_versions_are_not_markup(self):
  apps=ET.fromstring('<apps><app id="dev" version="&lt;img src=x&gt;">RAT-TUBE</app></apps>')
  with patch.object(r,'read_xml',side_effect=[INFO,apps]):
   self.assertEqual(r.probe(TARGET)['error'],'invalid_version')
 def test_version_and_offline(self):
  apps=ET.fromstring('<apps><app id="dev" version="0.36.6">RAT-TUBE</app></apps>')
  with patch.object(r,'read_xml',side_effect=[INFO,apps]):self.assertEqual(r.probe(TARGET)['version'],'0.36.6')
  with patch.object(r,'read_xml',side_effect=TimeoutError()):self.assertEqual(r.probe(TARGET)['error'],'unreachable')
 def test_private_terminal_not_shell_command(self):
  cmd=r.terminal_command('both')
  self.assertEqual(cmd[0],'xdg-terminal-exec');self.assertEqual(cmd[-2:],['install','both'])
  self.assertNotIn('sh',cmd);self.assertNotIn('--user',cmd);self.assertNotIn('--password',cmd)
if __name__=='__main__':unittest.main()
