"""Capture only the authorized API additions; fail if historical schemas change."""
import hashlib
import json
from pathlib import Path
from backend.app import app

root = Path(__file__).resolve().parents[3]
evidence = Path(__file__).resolve().parent
baseline = json.loads((root / 'docs/evidence/refactor/openapi-baseline.json').read_text())
current = app.openapi()
paths = {'/api/lecture-library', '/api/lecture/{lecture_id}/lifecycle'}
assert set(current['paths']) - set(baseline['paths']) == paths
for path, spec in baseline['paths'].items():
    assert current['paths'][path] == spec, path
for name, spec in baseline['components']['schemas'].items():
    assert current['components']['schemas'][name] == spec, name
extension = {'paths': {path: current['paths'][path] for path in sorted(paths)},
             'schemas': {name: spec for name, spec in current['components']['schemas'].items()
                         if name not in baseline['components']['schemas']}}
assert set(extension['schemas']) == {'LectureLifecycleRequest', 'LectureLifecycleResponse',
                                    'LectureLibraryItem', 'LectureLibraryCounts', 'LectureLibraryResponse'}
(evidence / 'openapi-extension.json').write_text(json.dumps(extension, ensure_ascii=False, indent=2) + '\n')
api_file = root / 'frontend/src/api/lectureLibrary.ts'
(evidence / 'frontend-api-extension.json').write_text(json.dumps({str(api_file.relative_to(root)):
    hashlib.sha256(api_file.read_bytes()).hexdigest()}, indent=2) + '\n')
print('Historical OpenAPI paths/schemas unchanged; two paths and five schemas captured.')
