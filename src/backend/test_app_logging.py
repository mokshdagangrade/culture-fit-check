import json
import logging
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from unittest.mock import MagicMock, patch

import fastapi
import pymongo.errors
from fastapi.testclient import TestClient
from bson import ObjectId
from app_logging import ActivityJSON, SafeDiagnostics, audit, request_id

with patch.dict(sys.modules, {'db': MagicMock()}):
    import main


class LoggingTests(unittest.TestCase):
    def test_activity_omits_content_and_credentials(self):
        record = logging.makeLogRecord({'msg': 'image.completed', 'activity_fields': {
            'project_id': '123', 'prompt': 'private brief', 'password': 'private password',
            'model': 'Bearer private-token'}})
        result = ActivityJSON().format(record)
        self.assertNotIn('private', result)
        self.assertEqual(json.loads(result)['project_id'], '123')

    def test_diagnostics_redacts_secrets_and_exception_message(self):
        try:
            raise ValueError('private user document')
        except ValueError:
            record = logging.makeLogRecord({'name': 'main', 'levelname': 'ERROR',
                'msg': 'Provider failed with configured-secret Bearer other-secret',
                'exc_info': sys.exc_info()})
        with patch.dict('os.environ', {'FLUX_KEY': 'configured-secret'}):
            result = SafeDiagnostics().format(record)
        for private in ['configured-secret', 'other-secret', 'private user document']:
            self.assertNotIn(private, result)
        self.assertIn('ValueError', result)

    def test_request_context_can_cross_generation_threads(self):
        token = request_id.set('campaign-request')
        try:
            context = copy_context()
            with ThreadPoolExecutor(1) as executor:
                self.assertEqual(executor.submit(context.run, request_id.get).result(), 'campaign-request')
        finally:
            request_id.reset(token)

    def test_api_records_route_without_query_or_request_body(self):
        with patch.object(main, 'audit') as events:
            response = TestClient(main.app).get('/missing?token=private-query')
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.headers['X-Request-ID'])
        fields = events.call_args.kwargs
        self.assertEqual(fields['status_code'], 404)
        self.assertNotIn('private-query', str(fields))
        self.assertIsNone(request_id.get())

    def test_browser_activity_is_scoped_and_allowlisted(self):
        user = {'_id': ObjectId()}
        main.app.dependency_overrides[main.get_current_user] = lambda: user
        self.addCleanup(main.app.dependency_overrides.clear)
        client = TestClient(main.app)
        with patch.object(main, 'owned_project', side_effect=fastapi.HTTPException(404, 'Project not found')):
            self.assertEqual(client.post('/activity', json={'event': 'draft_copied', 'project_id': str(ObjectId())}).status_code, 404)
        self.assertEqual(client.post('/activity', json={'event': 'arbitrary_payload'}).status_code, 422)
        with patch.object(main, 'audit') as events:
            self.assertEqual(client.post('/activity', json={'event': 'logout'}).status_code, 200)
        self.assertTrue(any(call.args[0] == 'frontend.logout' for call in events.call_args_list))


if __name__ == '__main__':
    unittest.main()
