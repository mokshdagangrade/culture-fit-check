"""Owner-scoped PDF storage, independent of the workspace snapshot size."""
from datetime import datetime, timezone
import hashlib
from pathlib import PurePosixPath
import re
from bson import ObjectId, Binary
from pymongo.errors import DuplicateKeyError
from db import project_documents_collection
from document_processing import extract_pdf, DocumentError

PUBLIC_FIELDS = ('name','size','page_count','ocr_pages','char_count','warnings','status','created_at','source_index')


def summary(doc):
    return {'id':str(doc['_id']),**{key:doc.get(key) for key in PUBLIC_FIELDS}}


def prepared_document(raw, name, project_id, user_id):
    name = PurePosixPath(str(name).replace('\\','/')).name[:180]
    name = re.sub(r'[\x00-\x1f\x7f]', '', name) or 'document.pdf'
    if not name.lower().endswith('.pdf'):
        raise DocumentError('Select a .pdf file.')
    return {'_id':ObjectId(),'project_id':project_id,'user_id':user_id,'name':name,
            'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'original':Binary(raw),
            'created_at':datetime.now(timezone.utc),**extract_pdf(raw)}


def store_document(doc):
    try:
        project_documents_collection.insert_one(doc)
        return doc
    except DuplicateKeyError:
        return project_documents_collection.find_one({'project_id':doc['project_id'],'sha256':doc['sha256'],'user_id':doc['user_id']})


def list_documents(project_id, user_id, include_text=False):
    projection={'original':0} if include_text else {**{key:1 for key in PUBLIC_FIELDS},'_id':1}
    return list(project_documents_collection.find({'project_id':project_id,'user_id':user_id},projection).sort('created_at',1))
