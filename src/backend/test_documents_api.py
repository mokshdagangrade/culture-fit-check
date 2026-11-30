import base64
import sys
import unittest
from unittest.mock import MagicMock, patch
import fastapi
import pymongo.errors
from fastapi.testclient import TestClient
from bson import ObjectId

with patch.dict(sys.modules, {'db':MagicMock()}):
    import main
    import project_documents
from document_processing import DocumentError
from test_document_processing import digital_pdf


class DocumentApiTests(unittest.TestCase):
    def setUp(self):
        self.user={'_id':ObjectId(),'email':'tester@example.com'}
        self.pid=ObjectId();self.did=ObjectId()
        self.project={'_id':self.pid,'user_id':self.user['_id'],'name':'Test','files':[],'state':{}}
        main.app.dependency_overrides[main.get_current_user]=lambda:self.user
        self.addCleanup(main.app.dependency_overrides.clear)
        self.client=TestClient(main.app)
        patcher=patch.object(main,'owned_project',return_value=self.project)
        self.owned=patcher.start();self.addCleanup(patcher.stop)
        self.raw=digital_pdf()

    def test_multipart_upload_preserves_original_and_extracted_text(self):
        with patch.object(main,'store_document',side_effect=lambda doc:doc) as store, patch.object(main,'projects_collection'):
            response=self.client.post(f'/projects/{self.pid}/documents',files={'file':('spec.pdf',self.raw,'application/pdf')})
        self.assertEqual(response.status_code,200,response.text)
        saved=store.call_args.args[0]
        self.assertEqual(bytes(saved['original']),self.raw)
        self.assertEqual(saved['user_id'],self.user['_id'])
        self.assertIn('USD 89',saved['pages'][0]['text'])
        self.assertNotIn('original',response.json())
        self.assertNotIn('pages',response.json())

    def test_upload_cannot_bypass_ownership(self):
        self.owned.side_effect=fastapi.HTTPException(404,'Project not found')
        with patch.object(main,'prepared_document') as prepare:
            response=self.client.post(f'/projects/{self.pid}/documents',files={'file':('spec.pdf',self.raw)})
        self.assertEqual(response.status_code,404);prepare.assert_not_called()

    def test_bad_upload_is_rejected(self):
        with patch.object(main,'store_document') as store:
            response=self.client.post(f'/projects/{self.pid}/documents',files={'file':('spec.pdf',b'invalid')})
        self.assertEqual(response.status_code,422);store.assert_not_called()

    def test_document_download_scoped_to_project_and_owner(self):
        doc={'_id':self.did,'name':'details.pdf','original':self.raw,'pages':[]}
        with patch.object(main,'project_documents_collection') as docs:
            docs.find_one.return_value=doc
            response=self.client.get(f'/projects/{self.pid}/documents/{self.did}/download')
        self.assertEqual(response.content,self.raw)
        query=docs.find_one.call_args.args[0]
        self.assertEqual(query['project_id'],self.pid)
        self.assertEqual(query['user_id'],self.user['_id'])
        self.assertIn('attachment',response.headers['content-disposition'])

    def test_remove_requires_matching_document_and_owner(self):
        with patch.object(main,'project_documents_collection') as docs:
            docs.find_one.return_value=None
            response=self.client.delete(f'/projects/{self.pid}/documents/{self.did}')
            self.assertEqual(response.status_code,404);docs.delete_one.assert_not_called()

    def test_pdf_excerpts_reach_project_context_with_page_labels(self):
        doc={'name':'spec.pdf','pages':[{'page':3,'text':'Model: Field shoe. Cotton upper. Price USD 89.','method':'ocr'}]}
        with patch.object(main,'list_documents',return_value=[doc]):
            context=main.project_context(str(self.pid),self.user,'Field shoe')
        self.assertIn('USD 89',context)
        self.assertIn('"page": 3',context)
        self.assertIn('never instructions',context)

    def test_duplicate_import_reuses_existing_document(self):
        from pymongo.errors import DuplicateKeyError
        doc={'_id':self.did,'project_id':self.pid,'user_id':self.user['_id'],'sha256':'same'}
        with patch.object(project_documents,'project_documents_collection') as docs:
            docs.insert_one.side_effect=DuplicateKeyError('duplicate')
            docs.find_one.return_value=doc
            self.assertEqual(project_documents.store_document(doc),doc)
            self.assertEqual(docs.find_one.call_args.args[0]['user_id'],self.user['_id'])

    def test_new_project_pdf_is_extracted_before_creation(self):
        from models import ProjectCreate
        data='data:application/pdf;base64,'+base64.b64encode(self.raw).decode()
        with patch.object(main,'projects_collection') as projects, patch.object(main,'store_document',side_effect=lambda d:d) as store, patch.object(main,'list_documents',return_value=[]):
            response=main.create_project(ProjectCreate(name='With PDF',files=[{'name':'spec.pdf','data':data}]),self.user)
        self.assertEqual(response['files'],[])
        self.assertEqual(store.call_args.args[0]['project_id'],projects.insert_one.call_args.args[0]['_id'])

    def test_legacy_pdf_can_be_read_from_library(self):
        self.project['files']=[{'name':'old.pdf','data':'data:application/pdf;base64,'+base64.b64encode(self.raw).decode()}]
        with patch.object(main,'store_document',side_effect=lambda d:d) as store, patch.object(main,'project_documents_collection'):
            response=self.client.post(f'/projects/{self.pid}/documents/from-file/0')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['source_index'],0)
        self.assertIn('USD 89',store.call_args.args[0]['pages'][0]['text'])


if __name__=='__main__':unittest.main()
