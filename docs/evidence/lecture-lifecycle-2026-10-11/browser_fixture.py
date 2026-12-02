"""Disposable browser acceptance server; actual lifecycle API, synthetic course data."""
from datetime import datetime, timedelta
import os
from pathlib import Path
import socket
import sys
import tempfile

root = Path(__file__).resolve().parents[3]
directory = Path(tempfile.mkdtemp(prefix='professorai-lifecycle-browser-', dir='/private/tmp'))
os.chdir(directory)
sys.path.insert(0, str(root))
os.environ.update(DATABASE_URL=f'sqlite:///{directory / "business.db"}',
                  OPENROUTER_API_KEY='sk-test-only', OPENAI_API_KEY='sk-test-only',
                  MODEL_NAME='test-model', OTEL_SDK_DISABLED='true',
                  CREWAI_DISABLE_TELEMETRY='true', DO_NOT_TRACK='1',
                  CREWAI_STORAGE_DIR=str(directory / 'crewai'))
for setting, folder in [('STORAGE_DIR', 'storage'), ('UPLOAD_DIR', 'uploads'),
                        ('MARKDOWN_DIR', 'markdown'), ('VECTOR_DIR', 'vectors'),
                        ('PROFILE_DIR', 'profile')]:
    os.environ[setting] = str(directory / folder)

import pymupdf
import uvicorn
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from backend.app import app
from backend.database.db import SessionLocal
from backend.database.init_db import init_database
from backend.database.models import Lecture, ChatHistory
from backend.services.markdown_service import MarkdownService

dist = Path(sys.argv[1]).resolve()
assert (dist / 'index.html').is_file()
init_database()
pdf = directory / '教材-fixture.pdf'
with pymupdf.open() as document:
    page = document.new_page()
    page.insert_text((72, 72), 'Synthetic textbook for lifecycle acceptance. No user data.')
    document.save(pdf)
markdown = '# 生命周期验收\n\n这份讲义仅用于临时浏览器验收。\n\n## 保留学习资料\n\n归档仍可阅读教材与问答。删除可恢复，文件仍保留。\n\n## 练习\n\n恢复不会新建课程 ID。'
with SessionLocal() as db:
    for index in range(1, 36):
        path = directory / f'{index}.md'; path.write_text(markdown)
        row = Lecture(title=f'生命周期验收课程 {index:02}', prompt='synthetic test', status='completed',
                      markdown_path=str(path), pdf_path=str(pdf) if index == 35 else None,
                      created_at=datetime(2026, 10, 10) + timedelta(minutes=index))
        db.add(row); db.flush(); MarkdownService.save_sections(db, row.id, markdown)
        if index == 35: db.add(ChatHistory(lecture_id=row.id, question='归档是否可继续学习？', answer='可以，课程内容和教材均保留。'))
    for title, trashed in [('已归档的线性代数', False), ('可恢复的概率课', True)]:
        path = directory / (title + '.md'); path.write_text(markdown)
        row = Lecture(title=title, prompt='synthetic test', status='completed', markdown_path=str(path),
                      archived_at=datetime(2026, 10, 11), deleted_at=datetime(2026, 10, 11, 1) if trashed else None,
                      lifecycle_revision=2 if trashed else 1)
        db.add(row); db.flush(); MarkdownService.save_sections(db, row.id, markdown)
    db.commit()

@app.middleware('http')
async def no_model_calls(request, next_handler):
    if request.method == 'POST' and request.url.path in {'/api/lecture', '/api/chat', '/api/practice/generate', '/api/practice/submit'}:
        return JSONResponse({'detail': '浏览器验收环境禁用模型调用'}, status_code=503)
    return await next_handler(request)

app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='acceptance-assets')
@app.get('/{path:path}', include_in_schema=False)
async def spa(path: str):
    if path.startswith('api/'):
        return JSONResponse({'detail': 'Not found'}, status_code=404)
    return FileResponse(dist / 'index.html')

listen = socket.socket()
listen.bind(('127.0.0.1', 0)); listen.listen(128)
print(f'ACCEPTANCE_URL=http://127.0.0.1:{listen.getsockname()[1]}/lecture', flush=True)
print(f'ISOLATED_DATA={directory}', flush=True)
uvicorn.Server(uvicorn.Config(app, log_level='info')).run(sockets=[listen])
