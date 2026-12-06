import importlib
import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest import mock


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_history'), 'history model is missing')
        self.history = importlib.import_module('tools.council_history')

    def snapshot(self, observed_at='2026-01-01T09:00:00Z', items=None, complete=True):
        return {
            'schema': 1,
            'project': {'id': 'PVT_test', 'number': 21, 'title': 'Delivery', 'url': 'https://github.com/users/login/projects/21'},
            'repository': 'owner/name', 'observedAt': observed_at, 'complete': complete,
            'items': items if items is not None else [
                {'itemId': 'item-a', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 2},
                {'itemId': 'item-b', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 3},
            ],
            'iterations': [{'id': 'iter-1', 'title': 'Sprint 1', 'startDate': '2026-01-01', 'duration': 14}],
            'coverage': {}, 'errors': [],
        }

    def capture(self, **changes):
        return self.history.capture_snapshot(self.root, self.snapshot(**changes))

    def test_capture_is_complete_private_bounded_and_idempotent(self):
        first = self.capture()
        directory = self.root / '.ai/council/runtime/history'
        path = directory / f"{first['observationId']}.json"
        self.assertEqual(first['counts'], {'todo': 1, 'done': 1})
        self.assertEqual(first['items'][0], {'itemId': 'item-a', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 2})
        self.assertNotIn('title', first['items'][0])
        self.assertNotIn('url', first['items'][0])
        before = path.read_bytes()
        repeated = self.capture()
        self.assertEqual(repeated['observationId'], first['observationId'])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list(directory.glob('*.json'))), 1)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(ValueError):
            self.capture(complete=False)
        self.assertEqual(path.read_bytes(), before)

    def test_changed_content_same_time_is_distinct_and_capture_is_bounded(self):
        first = self.capture()
        changed = self.capture(items=[{'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2}])
        self.assertNotEqual(changed['observationId'], first['observationId'])
        with mock.patch.object(self.history, 'MAX_OBSERVATIONS', 1):
            with self.assertRaises(ValueError):
                self.capture(observed_at='2026-01-02T09:00:00Z')
        self.assertEqual(len(list((self.root / '.ai/council/runtime/history').glob('*.json'))), 2)

    def test_history_rejects_malformed_and_symlink_records_without_hiding_valid(self):
        first = self.capture()
        directory = self.root / '.ai/council/runtime/history'
        (directory / 'bad.json').write_text('{invalid')
        target = self.root / 'outside.json'
        target.write_text('{}')
        (directory / 'linked.json').symlink_to(target)
        model = self.history.load_history(self.root)
        self.assertEqual([item['observationId'] for item in model['observations']], [first['observationId']])
        self.assertEqual(len(model['errors']), 2)
        self.assertEqual(model['baseline'], {'status': 'available', 'missing': False, 'observedAt': '2026-01-01T09:00:00Z', 'effectiveAt': '2026-01-01T09:00:00Z'})

    def test_explicit_purge_removes_only_expired_regular_records(self):
        old = self.capture(observed_at='2025-12-01T09:00:00Z')
        current = self.capture(observed_at='2026-03-01T09:00:00Z')
        directory = self.root / '.ai/council/runtime/history'
        linked = directory / 'linked.json'
        linked.symlink_to(directory / f'{old["observationId"]}.json')
        model = self.history.load_history(self.root, now='2026-03-11T00:00:00Z')
        self.assertEqual(model['retention']['expired'], 1)
        removed = self.history.purge_history(self.root, '2026-01-01T00:00:00Z')
        self.assertEqual(removed, 1)
        self.assertFalse((directory / f'{old["observationId"]}.json').exists())
        self.assertTrue((directory / f'{current["observationId"]}.json').is_file())
        self.assertTrue(linked.is_symlink())
        model = self.history.load_history(self.root, now='2026-03-11T00:00:00Z')
        self.assertEqual(model['retention']['expired'], 0)

    def test_burndown_burnup_throughput_velocity_and_corrections(self):
        self.capture()
        self.capture(observed_at='2026-01-02T09:00:00Z', items=[
            {'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2},
            {'itemId': 'item-b', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 4},
            {'itemId': 'item-c', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 1},
        ])
        from tests.test_delivery import base_config
        value = base_config()
        value['fields']['estimate'] = 'PVT_estimate'
        config = self.root / '.ai/council/project.json'
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({'delivery': value}))
        model = self.history.load_history(self.root)
        self.assertEqual([point['total'] for point in model['series']], [2, 3])
        self.assertEqual([point['done'] for point in model['series']], [1, 1])
        self.assertEqual([point['remaining'] for point in model['series']], [1, 2])
        self.assertEqual(model['metrics']['throughput'], 1)
        self.assertEqual(model['metrics']['velocity'], 1.0)
        self.assertTrue(model['metrics']['provisional'])
        self.assertIn('added', model['events'][0]['summary'])
        self.assertTrue(any(event['type'] == 'reopened' and event['itemId'] == 'item-b' for event in model['events']))
        self.assertTrue(any(event['type'] == 'estimate-changed' and event['itemId'] == 'item-b' for event in model['events']))
        self.assertTrue(model['points']['available'])
        self.assertEqual(model['points']['series'][-1]['total'], 7)

    def test_missing_baseline_and_time_gap_remain_explicit(self):
        self.capture(observed_at='2026-01-02T09:00:00Z')
        self.capture(observed_at='2026-01-04T09:00:00Z')
        model = self.history.load_history(self.root, iteration='iter-1')
        self.assertTrue(model['baseline']['missing'])
        self.assertIsNone(model['metrics']['velocity'])
        self.assertEqual(len(model['coverage']['gaps']), 1)
        self.assertIn('2026-01-02', model['coverage']['gaps'][0]['from'])

    def test_reopen_does_not_double_count_earlier_completion_and_removals_are_visible(self):
        self.capture()
        self.capture(observed_at='2026-01-02T09:00:00Z', items=[
            {'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2},
            {'itemId': 'item-b', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 3},
        ])
        self.capture(observed_at='2026-01-03T09:00:00Z', items=[
            {'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2},
            {'itemId': 'item-b', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 3},
        ])
        model = self.history.load_history(self.root)
        self.assertEqual(model['metrics']['throughput'], 1)
        self.assertEqual(model['metrics']['velocityDenominatorDays'], 2.0)

    def test_points_require_explicit_mapping_and_complete_numeric_coverage(self):
        self.capture(items=[{'itemId': 'item-a', 'status': 'todo', 'iterationId': None, 'estimate': None}])
        model = self.history.load_history(self.root)
        self.assertFalse(model['points']['available'])
        self.assertIn('numeric', model['points']['reason'])
        config = self.root / '.ai/council/project.json'
        config.parent.mkdir(parents=True, exist_ok=True)
        from tests.test_delivery import base_config
        value = base_config()
        value['fields']['estimate'] = None
        config.write_text(json.dumps({'delivery': value}))
        self.history.purge_history(self.root, '2027-01-01T00:00:00Z')
        self.capture(items=[{'itemId': 'item-a', 'status': 'todo', 'iterationId': None, 'estimate': 1}])
        model = self.history.load_history(self.root)
        self.assertIn('mapping', model['points']['reason'])

    def test_history_partitions_repository_and_project_identity(self):
        self.capture()
        other = self.snapshot(observed_at='2026-01-02T09:00:00Z', items=[
            {'itemId': 'other-item', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 9},
        ])
        other['project']['id'] = 'PVT_other'
        self.history.capture_snapshot(self.root, other)
        ambiguous = self.history.load_history(self.root)
        self.assertEqual(ambiguous['series'], [])
        self.assertTrue(any('identity' in error.lower() for error in ambiguous['errors']))
        from tests.test_delivery import base_config
        config = self.root / '.ai/council/project.json'
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({'delivery': base_config()}))
        selected = self.history.load_history(self.root)
        self.assertEqual(selected['projectId'], 'PVT_test')
        self.assertEqual(len(selected['series']), 1)
        self.assertEqual(selected['series'][0]['total'], 2)
        malformed = base_config()
        malformed['project'] = []
        config.write_text(json.dumps({'delivery': malformed}))
        diagnosed = self.history.load_history(self.root)
        self.assertTrue(diagnosed['errors'])
        self.assertEqual(diagnosed['series'], [])

    def test_completion_before_iteration_start_does_not_inflate_velocity(self):
        self.capture(observed_at='2025-12-30T09:00:00Z', items=[
            {'itemId': 'item-a', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 2},
        ])
        self.capture(observed_at='2025-12-31T09:00:00Z', items=[
            {'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2},
        ])
        self.capture(observed_at='2026-01-02T09:00:00Z', items=[
            {'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2},
        ])
        model = self.history.load_history(self.root, iteration='iter-1')
        self.assertEqual(model['metrics']['throughput'], 0)
        self.assertEqual(model['metrics']['velocity'], 0.0)

    def test_truncated_reads_are_incomplete_and_purge_uses_full_locked_scan(self):
        old = self.capture(observed_at='2025-12-01T09:00:00Z')
        self.capture(observed_at='2026-01-02T09:00:00Z')
        with mock.patch.object(self.history, 'MAX_TOTAL_BYTES', 1):
            model = self.history.load_history(self.root)
            self.assertFalse(model['coverage']['complete'])
            self.assertIsNone(model['metrics']['velocity'])
            self.assertIsNone(model['metrics']['throughput'])
            self.assertEqual(self.history.purge_history(self.root, '2026-01-01T00:00:00Z'), 1)
        self.assertFalse((self.root / '.ai/council/runtime/history' / f'{old["observationId"]}.json').exists())

    def test_malformed_snapshot_containers_and_partial_completion_fail_cleanly(self):
        cases = []
        for change in ('schema', 'project', 'items', 'iterations', 'errors'):
            snapshot = self.snapshot()
            if change == 'schema':
                snapshot['schema'] = True
            elif change == 'project':
                snapshot['project'] = None
            elif change == 'items':
                snapshot['items'] = None
            elif change == 'iterations':
                snapshot['iterations'] = None
            else:
                snapshot['errors'] = ['partial']
            cases.append(snapshot)
        for snapshot in cases:
            with self.subTest(snapshot=snapshot):
                with self.assertRaises(ValueError):
                    self.history.capture_snapshot(self.root, snapshot)

    def test_unscheduled_and_iteration_selection_are_applied_per_observation(self):
        self.capture(items=[
            {'itemId': 'scheduled', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 1},
            {'itemId': 'unscheduled', 'status': 'done', 'iterationId': None, 'estimate': 1},
        ])
        unscheduled = self.history.load_history(self.root, iteration='unscheduled')
        self.assertEqual(unscheduled['series'][0]['total'], 1)
        self.assertEqual(unscheduled['series'][0]['done'], 1)
        scheduled = self.history.load_history(self.root, iteration='iter-1')
        self.assertEqual(scheduled['series'][0]['done'], 0)


if __name__ == '__main__':
    unittest.main()
