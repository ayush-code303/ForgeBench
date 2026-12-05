#!/usr/bin/env bash
set -u

mkdir -p /logs/verifier
cd /app

pytest -q --tb=short -p no:cacheprovider tests/
REG_STATUS=$?

if [ "$REG_STATUS" -ne 0 ]; then
  echo "0.0" > /logs/verifier/reward.txt
  exit 0
fi

pytest -q --tb=short -p no:cacheprovider --junitxml=/tmp/feature_results.xml /tests/test_feature_click_option_help_section_grouping.py
python - <<'PY'
import xml.etree.ElementTree as ET
from pathlib import Path

xml_path = Path('/tmp/feature_results.xml')
reward_path = Path('/logs/verifier/reward.txt')
if not xml_path.is_file():
    reward_path.write_text('0.0\n', encoding='utf-8')
    raise SystemExit(0)
root = ET.parse(xml_path).getroot()
suites = [root] if root.tag == 'testsuite' else list(root.findall('testsuite'))
total = sum(int(s.attrib.get('tests', 0)) for s in suites)
failed = sum(int(s.attrib.get('failures', 0)) + int(s.attrib.get('errors', 0)) + int(s.attrib.get('skipped', 0)) for s in suites)
passed = max(0, total - failed)
if total <= 0:
    reward = 0.0
elif passed == total:
    reward = 1.0
else:
    reward = round(passed / total, 4)
reward_path.write_text(f'{reward}\n', encoding='utf-8')
PY
exit 0
