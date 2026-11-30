"""Bounded PDF text/OCR extraction in an isolated worker process."""
import base64
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

MAX_BYTES = 6_000_000
MAX_PAGES = 25
MAX_TEXT = 120_000
WORKER_TIMEOUT = 90
_WORKERS = threading.BoundedSemaphore(2)


class DocumentError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def decode_pdf(data):
    if not isinstance(data, str) or ',' not in data or len(data) > MAX_BYTES * 4 // 3 + 100:
        raise DocumentError('Choose a PDF no larger than 6 MB.', 413)
    try:
        raw = base64.b64decode(data.split(',', 1)[1], validate=True)
    except ValueError:
        raise DocumentError('The PDF upload is not valid. Please upload the original file.') from None
    validate_pdf_bytes(raw)
    return raw


def validate_pdf_bytes(raw):
    if len(raw) > MAX_BYTES:
        raise DocumentError('PDF files must be no larger than 6 MB.', 413)
    if not raw or not raw.lstrip().startswith(b'%PDF-'):
        raise DocumentError('This file is not a readable PDF. Export it as PDF and try again.')


def ocr_page(page):
    import pymupdf
    import pytesseract
    from PIL import Image, ImageOps
    command = os.getenv('TESSERACT_CMD', '').strip()
    if command:
        pytesseract.pytesseract.tesseract_cmd = command
    # Cap rendering memory, including unusually large poster-sized pages.
    area = max(1, page.rect.width * page.rect.height)
    scale = min(300 / 72, math.sqrt(8_000_000 / area))
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    image = Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples)
    image = ImageOps.autocontrast(ImageOps.grayscale(image))
    return pytesseract.image_to_string(image, lang=os.getenv('PDF_OCR_LANG', 'eng'),
                                      config='--psm 3', timeout=15).strip()


def extract_pdf_pages(raw):
    import pymupdf
    validate_pdf_bytes(raw)
    start = time.monotonic()
    try:
        doc = pymupdf.open(stream=raw, filetype='pdf')
    except Exception:
        raise DocumentError('The PDF is damaged or cannot be opened. Re-export it and try again.') from None
    with doc:
        if doc.needs_pass:
            raise DocumentError('This PDF is password-protected. Upload an unlocked copy.')
        if not 0 < len(doc) <= MAX_PAGES:
            raise DocumentError(f'Upload a PDF with 1–{MAX_PAGES} pages. Split longer documents into smaller files.')
        pages, warnings, total = [], [], 0
        for index, page in enumerate(doc):
            if time.monotonic() - start > WORKER_TIMEOUT - 5:
                raise DocumentError('PDF processing took too long. Split the file into smaller PDFs and retry.', 408)
            text = page.get_text('text', sort=True).strip()
            method = 'text'
            # OCR covers scans as well as pages with a text header and a large scanned body.
            try:
                image_area = sum(abs(block['bbox'][2]-block['bbox'][0])*abs(block['bbox'][3]-block['bbox'][1])
                                 for block in page.get_image_info())
            except Exception:
                image_area = 0
            needs_ocr = len(re.sub(r'\s', '', text)) < 40 or image_area > abs(page.rect.width * page.rect.height) * .35
            warning = ''
            if needs_ocr:
                try:
                    scanned = ocr_page(page)
                    if len(scanned) > len(text):
                        text = scanned; method = 'ocr'
                except Exception as exc:
                    kind = type(exc).__name__
                    if kind == 'TesseractNotFoundError':
                        warning = 'OCR is unavailable. Install Tesseract on the backend server and retry.'
                    elif kind == 'TesseractError':
                        warning = 'OCR could not read this page. Check the configured OCR language packs.'
                    else:
                        warning = 'OCR failed or timed out on this page. Try a clearer scan or a smaller PDF.'
            if not text:
                warning = warning or 'No readable text was found; this page may be blank or contain only artwork.'
            if warning:
                warnings.append(f'Page {index+1}: {warning}')
            remaining = MAX_TEXT-total
            if len(text) > remaining:
                text = text[:remaining]
                warnings.append('Extracted text reached the 120,000-character limit. Split the PDF for complete coverage.')
            total += len(text)
            pages.append({'page':index+1,'text':text,'method':method,'warning':warning})
            if total >= MAX_TEXT:
                break
        if not total:
            raise DocumentError(warnings[0] if warnings else 'No readable text was found. Try a clearer scan.')
        return {'pages':pages,'page_count':len(doc),'ocr_pages':[p['page'] for p in pages if p['method']=='ocr'],
                'char_count':total,'warnings':warnings,'status':'partial' if warnings else 'ready'}


def extract_pdf(raw):
    validate_pdf_bytes(raw)
    with _WORKERS:
        try:
            result = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--worker'],
                                    input=raw, capture_output=True, timeout=WORKER_TIMEOUT,
                                    env={**{key:value for key,value in os.environ.items() if key in ('PATH','PYTHONPATH','TESSERACT_CMD','TESSDATA_PREFIX','PDF_OCR_LANG','TMPDIR','LANG','LC_ALL','SYSTEMROOT')}, 'OMP_THREAD_LIMIT':'1'})
        except subprocess.TimeoutExpired:
            raise DocumentError('PDF processing timed out. Split the file into smaller PDFs and retry.', 408) from None
    try:
        payload = json.loads(result.stdout)
    except (ValueError, UnicodeDecodeError):
        raise DocumentError('PDF processing could not finish. Check PDF/OCR dependencies or try a smaller document.') from None
    if 'error' in payload:
        raise DocumentError(payload['error'], payload.get('status',422))
    if result.returncode:
        raise DocumentError('PDF processing could not finish. Try re-exporting the document.')
    return payload


def select_document_passages(documents, query='', budget=20_000):
    """Select page-labelled excerpts within a shared budget; never silently use only page one."""
    terms = set(re.findall(r'\b\w{3,}\b', query.casefold())) - {'the','and','for','with','this','that','write','create','about','please'}
    candidates=[]
    for doc in documents:
        for page in doc.get('pages',[]):
            text=page.get('text','')
            for start in range(0,len(text),2500):
                chunk=text[start:start+2500]
                words=set(re.findall(r'\b\w{3,}\b',chunk.casefold()))
                score=len(terms & words)
                candidates.append((score,doc.get('name','PDF'),page['page'],chunk,page.get('method','text')))
    candidates.sort(key=lambda row:-row[0])
    result=[]
    for _,name,page,text,method in candidates:
        if budget <= 0:break
        text=text[:min(2500,budget)];budget-=len(text)
        result.append({'name':name,'page':page,'method':method,'text':text})
    return result


if __name__ == '__main__' and '--worker' in sys.argv:
    try:
        print(json.dumps(extract_pdf_pages(sys.stdin.buffer.read(MAX_BYTES+1))))
    except DocumentError as exc:
        print(json.dumps({'error':str(exc),'status':exc.status}));sys.exit(1)
    except ImportError:
        print(json.dumps({'error':'Install the backend PDF dependencies from requirements.txt before uploading PDFs.'}));sys.exit(1)
    except Exception:
        print(json.dumps({'error':'The PDF could not be processed. Re-export it and try again.'}));sys.exit(1)
