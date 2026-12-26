import os
import re
import secrets
import io
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.utils import safe_join
from flask import current_app
from werkzeug.utils import secure_filename

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_DOC_EXTS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}


def save_public_image(file_storage, subdir: str = "general", max_mb: int = 8) -> str:
    if not file_storage or not file_storage.filename:
        raise ValueError("No image file provided")
    fname = secure_filename(file_storage.filename)
    ext = os.path.splitext(fname)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise ValueError("Only JPG, PNG, or WEBP images are allowed")

    data = file_storage.read()
    if len(data) > max_mb * 1024 * 1024:
        raise ValueError(f"Image exceeds {max_mb} MB size limit")
    if len(data) == 0:
        raise ValueError("Uploaded image file is empty")

    data, ext = _validated_image(data)
    out_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], subdir)
    os.makedirs(out_dir, exist_ok=True)
    new_name = f"{secrets.token_hex(8)}{ext}"
    abs_path = os.path.join(out_dir, new_name)
    with open(abs_path, "wb") as f:
        f.write(data)
    return f"static/uploads/{subdir}/{new_name}"


def save_private_document(file_storage, user_id: int, max_mb: int = 10):
    if not file_storage or not file_storage.filename:
        raise ValueError("No document file provided")
    fname = secure_filename(file_storage.filename)
    ext = os.path.splitext(fname)[1].lower()
    if ext not in ALLOWED_DOC_EXTS:
        raise ValueError("Only PDF, JPG, PNG, or WEBP documents are allowed")

    data = file_storage.read()
    if len(data) > max_mb * 1024 * 1024:
        raise ValueError(f"Document exceeds {max_mb} MB size limit")
    if len(data) == 0:
        raise ValueError("Uploaded document is empty")

    user_dir = os.path.join(current_app.config["PRIVATE_STORAGE_DIR"], f"user_{user_id}")
    os.makedirs(user_dir, exist_ok=True)
    key = f"user_{user_id}/{secrets.token_hex(10)}{ext}"
    abs_path = os.path.join(current_app.config["PRIVATE_STORAGE_DIR"], key)
    with open(abs_path, "wb") as f:
        f.write(data)
    mime = file_storage.mimetype or ("application/pdf" if ext == ".pdf" else "image/jpeg")
    return key, len(data), mime

def _validated_image(data):
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("JPEG","PNG","WEBP") or im.width*im.height>25_000_000:raise ValueError("Unsupported image or image too large")
            im.load();im=ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((2400,2400))
            out=io.BytesIO();im.save(out,format="JPEG",quality=90)
            return out.getvalue(),".jpg"
    except (OSError,UnidentifiedImageError,Image.DecompressionBombError):
        raise ValueError("Upload a valid JPG, PNG or WEBP image")

def private_image_path(key):
    if not re.fullmatch(r"user_[0-9]+/[a-z_]+/(?:ann_)?[a-f0-9]+\.jpg", key):raise ValueError("Invalid storage path")
    path=safe_join(current_app.config["PRIVATE_STORAGE_DIR"],key)
    if not path:raise ValueError("Invalid storage path")
    return path

def save_private_image(file_storage,user_id,subdir="damage",max_mb=8):
    if not file_storage or not file_storage.filename:raise ValueError("Choose an image")
    data=file_storage.read(max_mb*1024*1024+1)
    if not data or len(data)>max_mb*1024*1024:raise ValueError("Image is empty or exceeds size limit")
    data,ext=_validated_image(data)
    key=f"user_{int(user_id)}/{subdir}/{secrets.token_hex(16)}{ext}"
    path=private_image_path(key);os.makedirs(os.path.dirname(path),exist_ok=True)
    with open(path,"wb") as f:f.write(data)
    return key
