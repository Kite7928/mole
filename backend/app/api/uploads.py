"""管理员图片上传。

编辑器粘贴/拖拽图片走这里，文件落在 settings.UPLOAD_DIR，
通过 /uploads/<name> 同源访问。仅接受图片，大小受 MAX_UPLOAD_SIZE 限制。
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from ..core.config import settings

router = APIRouter()

_CONTENT_TYPE_SUFFIX = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


@router.post("/upload")
@router.post("/upload/", include_in_schema=False)
async def upload_image(file: UploadFile = File(...)) -> dict:
    suffix = _CONTENT_TYPE_SUFFIX.get(file.content_type or "")
    if suffix is None:
        original_suffix = Path(file.filename or "").suffix.lower()
        if original_suffix not in _ALLOWED_SUFFIXES:
            raise HTTPException(status_code=415, detail="仅支持 JPG/PNG/WebP/GIF 图片")
        suffix = ".jpg" if original_suffix == ".jpeg" else original_suffix

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(data) > settings.MAX_UPLOAD_SIZE:
        limit_mb = settings.MAX_UPLOAD_SIZE // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"图片不能超过 {limit_mb}MB")

    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"
    await run_in_threadpool((upload_dir / filename).write_bytes, data)

    return {"url": f"/uploads/{filename}", "filename": filename, "size": len(data)}
