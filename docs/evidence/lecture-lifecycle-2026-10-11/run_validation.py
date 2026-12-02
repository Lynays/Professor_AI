"""Run verification with isolated data, fake credentials and existing dependencies."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = Path(__file__).resolve().parent
PYTHON = Path('/Users/wanghaoxuan/.codex/worktrees/8274/ProfessorAI/.venv/bin/python')
PACKAGES = Path('/Users/wanghaoxuan/.codex/worktrees/8274/ProfessorAI/frontend/node_modules')


def backend(label, selectors):
    temporary = Path(tempfile.mkdtemp(prefix='professorai-lifecycle-test-', dir='/private/tmp'))
    environment = {**os.environ, 'PYTHONPATH': f'{ROOT}:{ROOT / "tests"}',
                   'DATABASE_URL': f'sqlite:///{temporary / "business.db"}',
                   'OPENROUTER_API_KEY': 'sk-test-only', 'OPENAI_API_KEY': 'sk-test-only',
                   'MODEL_NAME': 'test-model', 'OTEL_SDK_DISABLED': 'true',
                   'CREWAI_DISABLE_TELEMETRY': 'true', 'DO_NOT_TRACK': '1',
                   'CREWAI_STORAGE_DIR': str(temporary / 'crewai')}
    for setting, folder in [('STORAGE_DIR', 'storage'), ('UPLOAD_DIR', 'uploads'),
                            ('MARKDOWN_DIR', 'markdown'), ('VECTOR_DIR', 'vectors'),
                            ('PROFILE_DIR', 'profile')]:
        environment[setting] = str(temporary / folder)
    (temporary / 'crewai').mkdir()
    selected = selectors or ['tests']
    command = [str(PYTHON), '-m', 'pytest', '-q', *[str(ROOT / p) for p in selected]]
    result = subprocess.run(command, cwd=temporary, env=environment, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = EVIDENCE / f'backend-{label}.log'
    log.write_text('COMMAND: ' + ' '.join(command) + '\nCWD: isolated temporary directory\n'
                   + result.stdout + f'\nEXIT_CODE: {result.returncode}\n')
    print(log)
    print('\n'.join(result.stdout.splitlines()[-14:]))
    return result.returncode


def frontend(label, selectors):
    target = ROOT / 'frontend/node_modules'
    if target.exists() or target.is_symlink():
        raise RuntimeError('Refusing to replace an existing dependency directory')
    temporary = Path(tempfile.mkdtemp(prefix='professorai-lifecycle-fe-', dir='/private/tmp'))
    target.mkdir()
    try:
        for item in PACKAGES.iterdir():
            if item.name not in {'.vite', '.vite-temp', '.tmp'}:
                (target / item.name).symlink_to(item, target_is_directory=item.is_dir())
        for name in ('.vite', '.vite-temp', '.tmp'):
            (target / name).mkdir()
        commands = [['npm', 'test'], ['npm', 'run', 'lint'],
                    ['npm', 'run', 'build', '--', '--outDir', str(temporary / 'dist')]]
        if selectors:
            commands = [['npm', 'test', '--', *selectors, '--reporter=verbose']]
        status = 0
        for index, command in enumerate(commands):
            result = subprocess.run(command, cwd=ROOT / 'frontend', text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            log = EVIDENCE / f'frontend-{label}-{index + 1}.log'
            log.write_text('COMMAND: ' + ' '.join(command) + '\n' + result.stdout
                           + f'\nEXIT_CODE: {result.returncode}\n')
            print(log)
            print('\n'.join(result.stdout.splitlines()[-10:]))
            status = max(status, int(result.returncode != 0))
        return status
    finally:
        shutil.rmtree(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('suite', choices=['backend', 'frontend'])
    parser.add_argument('--label', default='final')
    parser.add_argument('selectors', nargs='*')
    arguments = parser.parse_args()
    raise SystemExit(backend(arguments.label, arguments.selectors) if arguments.suite == 'backend'
                     else frontend(arguments.label, arguments.selectors))
