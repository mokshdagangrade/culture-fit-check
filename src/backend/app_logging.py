"""Rotating diagnostics and content-free activity records for the backend."""
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import traceback

request_id = ContextVar('request_id', default=None)
DEFAULT_DIR = Path(__file__).resolve().parents[2] / 'logs'
FIELDS = {'actor_id','project_id','document_id','request_id','method','route','status_code','duration_ms',
          'state','content_type','prompt_chars','result_count','selected_count','candidate_count','rank_method',
          'file_bytes','page_count','ocr_page_count','warning_count','document_count','reference_count',
          'selected_draft_count','feedback','message_count','model','asset_kind','exception_type','changed_fields'}


def redact(text):
    text = str(text)
    for key,value in os.environ.items():
        if value and len(value) >= 4 and (key.endswith(('_KEY','_TOKEN','_SECRET','_URI')) or key in ('HF_TOKEN','JWT_SECRET')):
            text = text.replace(value,'[REDACTED]')
    text = re.sub(r'(?i)bearer\s+[^\s,;]+','Bearer [REDACTED]',text)
    text = re.sub(r'\b(?:hf_|cfut_)[A-Za-z0-9_-]+','[REDACTED]',text)
    text = re.sub(r'data:[^\s,]+;base64,[A-Za-z0-9+/=]+','[IMAGE/DOCUMENT DATA OMITTED]',text)
    text = re.sub(r'(https?://[^\s?]+)\?[^\s]+',r'\1?[QUERY OMITTED]',text)
    text = re.sub(r'(?i)(api[_-]?key|token|password|secret)=([^&\s]+)',r'\1=[REDACTED]',text)
    return text


class SafeDiagnostics(logging.Formatter):
    def format(self, record):
        stamp=datetime.fromtimestamp(record.created,timezone.utc).isoformat()
        message=redact(record.getMessage()).replace('\n','\\n').replace('\r','\\r')[:2000]
        line=f'{stamp} {record.levelname} {record.name} request_id={request_id.get() or "-"} {message}'
        if record.exc_info:
            # Stack locations are useful; exception text can echo credentials or submitted content.
            locations=traceback.extract_tb(record.exc_info[2])
            line+=' exception='+record.exc_info[0].__name__+' stack='+','.join(f'{Path(f.filename).name}:{f.lineno}:{f.name}' for f in locations)
        return line


class ActivityJSON(logging.Formatter):
    def format(self, record):
        payload={'timestamp':datetime.fromtimestamp(record.created,timezone.utc).isoformat(),
                 'level':record.levelname,'event':record.getMessage(),'request_id':request_id.get()}
        for key,value in getattr(record,'activity_fields',{}).items():
            if key not in FIELDS or value is None:continue
            if isinstance(value,(bool,int,float)):
                payload[key]=value
            elif isinstance(value,(list,tuple)):
                payload[key]=[redact(str(v))[:120] for v in value[:20]]
            else:
                payload[key]=redact(str(value))[:180]
        return json.dumps(payload,ensure_ascii=False,allow_nan=False)


class AppModulesOnly(logging.Filter):
    def filter(self, record):
        return record.name.split('.')[0] in {'main','llm','auth','image_generation','document_processing',
                                            'project_documents','services','wavelength'} and record.name!='wavelength.activity'


def configure_logging(directory=None):
    folder=Path(directory or os.getenv('WAVELENGTH_LOG_DIR') or DEFAULT_DIR)
    folder.mkdir(parents=True,exist_ok=True)
    pid=os.getpid()
    root=logging.getLogger()
    for handler in root.handlers:
        if getattr(handler,'wavelength_handler',False):return folder
    level=getattr(logging,os.getenv('WAVELENGTH_LOG_LEVEL','INFO').upper(),logging.INFO)
    diagnostics=RotatingFileHandler(folder/f'app-{pid}.log',maxBytes=5_000_000,backupCount=5,encoding='utf-8')
    diagnostics.setFormatter(SafeDiagnostics());diagnostics.addFilter(AppModulesOnly())
    diagnostics.wavelength_handler=True;diagnostics.setLevel(level)
    root.addHandler(diagnostics);root.setLevel(min(root.level or level,level))
    activity=logging.getLogger('wavelength.activity');activity.setLevel(logging.INFO);activity.propagate=False
    events=RotatingFileHandler(folder/f'activity-{pid}.jsonl',maxBytes=5_000_000,backupCount=5,encoding='utf-8')
    events.setFormatter(ActivityJSON());activity.addHandler(events)
    logging.getLogger('main').info('Application logging initialized')
    return folder


def audit(event, **fields):
    # Event names are code-defined; fields have a strict metadata allowlist.
    if not re.fullmatch(r'[a-z][a-z0-9_.]{0,79}',event):
        return
    logging.getLogger('wavelength.activity').info(event,extra={'activity_fields':{k:v for k,v in fields.items() if k in FIELDS}})
