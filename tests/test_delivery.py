import copy
import json
import pathlib
import tempfile
import unittest
from datetime import datetime, timezone

from tools.council_delivery import (
    derive_delivery,
    load_delivery_config,
    normalize_project,
    validate_delivery_config,
)


ROOT = pathlib.Path(__file__).resolve().parent
FIXTURES = ROOT / 'fixtures/github'
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def fixture(name):
    return json.loads((FIXTURES / f'{name}.json').read_text())


def base_config():
    return {
        'version': 1,
        'repository': 'owner/name',
        'project': {'ownerType': 'user', 'owner': 'login', 'number': 21, 'id': 'PVT_test'},
        'fields': {
            'status': {
                'id': 'PVTSSF_test',
                'categories': {
                    'todo': ['opt-t'], 'inProgress': ['opt-i'], 'review': [],
                    'blocked': [], 'done': ['opt-d'],
                },
            },
            'iteration': {'id': 'PVTIF_test'},
            'priority': None,
            'estimate': None,
        },
        'selectedIterationId': None,
        'eligibility': {
            'includePullRequests': False, 'includeDrafts': False,
            'excludeParents': True, 'excludeLabels': [],
        },
        'calendar': {'timezone': 'UTC', 'workdays': [1, 2, 3, 4, 5], 'holidays': []},
        'refresh': {'staleAfterSeconds': 900, 'maxItems': 2000},
    }


class DeliveryConfigTests(unittest.TestCase):
    def test_absent_optional_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            self.assertIsNone(load_delivery_config(root))
            (root / '.ai/council').mkdir(parents=True)
            (root / '.ai/council/project.json').write_text('{}')
            self.assertIsNone(load_delivery_config(root))
            (root / '.ai/council/project.json').write_text(json.dumps({'delivery': base_config()}))
            self.assertEqual(load_delivery_config(root)['repository'], 'owner/name')

    def test_rejects_invalid_config(self):
        cases = (
            ('repository', 'invalid'),
            ('repository', 'owner/name/extra'),
            ('version', 2),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                config = base_config()
                config[key] = value
                self.assertTrue(validate_delivery_config(config))
        config = base_config()
        config['project']['ownerType'] = 'team'
        self.assertTrue(validate_delivery_config(config))
        config = base_config()
        config['project']['number'] = 0
        self.assertTrue(validate_delivery_config(config))
        config['calendar']['timezone'] = 'Not/AZone'
        self.assertTrue(validate_delivery_config(config))

    def test_live_schema_distinguishes_missing_config_from_new_unmapped_option(self):
        config = base_config()
        live = {'fields': [{'id': 'PVTSSF_test', 'options': [{'id': 'opt-t'}, {'id': 'opt-i'}, {'id': 'opt-d'}, {'id': 'opt-new'}]}, {'id': 'PVTIF_test', 'options': []}]}
        self.assertEqual(validate_delivery_config(config, live), [])
        config['fields']['iteration'] = {'id': 'missing'}
        self.assertTrue(validate_delivery_config(config, live))


class DeliveryNormalizationTests(unittest.TestCase):
    def test_valid_fixture_preserves_native_fields(self):
        snapshot = normalize_project(fixture('valid'), base_config(), '2026-12-05T12:00:00Z')
        self.assertTrue(snapshot['complete'])
        self.assertEqual(len(snapshot['items']), 4)
        self.assertEqual(snapshot['coverage']['unmapped'], 1)
        item = snapshot['items'][0]
        self.assertEqual(item['status'], 'inProgress')
        self.assertEqual(item['statusId'], 'opt-i')
        self.assertEqual(item['iterationId'], 'iter-1')
        self.assertEqual(item['blockedBy'][0]['number'], 41)
        self.assertEqual(item['priority'], 'P1')
        self.assertIsNone(item['estimate'])

    def test_no_iteration_is_explicit(self):
        config = base_config()
        config['fields']['iteration'] = None
        snapshot = normalize_project(fixture('no-iteration'), config, '2026-12-05T12:00:00Z')
        self.assertIsNone(snapshot['items'][0]['iterationId'])
        self.assertEqual(snapshot['iterations'], [])

    def test_mixed_repository_is_excluded_and_counted(self):
        snapshot = normalize_project(fixture('mixed-repository'), base_config(), '2026-12-05T12:00:00Z')
        self.assertEqual(len(snapshot['items']), 1)
        self.assertEqual(snapshot['coverage']['excluded']['otherRepository'], 1)
        self.assertEqual(snapshot['coverage']['rawItems'], 2)

    def test_ineligible_classes_are_excluded(self):
        config = base_config()
        config['eligibility']['excludeLabels'] = ['exclude-me']
        snapshot = normalize_project(fixture('ineligible-items'), config, '2026-12-05T12:00:00Z')
        self.assertEqual([item['number'] for item in snapshot['items']], [5])
        self.assertEqual(snapshot['coverage']['excluded'], {
            'pullRequest': 1, 'draft': 1, 'archived': 1, 'redacted': 1,
            'parent': 1, 'excludedLabel': 1, 'otherRepository': 0,
        })

    def test_invalid_links_are_dropped(self):
        payload = fixture('valid')
        payload['items'][0]['content']['url'] = 'javascript:alert(1)'
        payload['items'][0]['blockedBy'][0]['url'] = 'https://example.com/not-github'
        snapshot = normalize_project(payload, base_config(), '2026-12-05T12:00:00Z')
        self.assertIsNone(snapshot['items'][0]['url'])
        self.assertIsNone(snapshot['items'][0]['blockedBy'][0]['url'])

    def test_duplicate_ids_and_partial_errors_fail_completeness(self):
        payload = fixture('valid')
        payload['items'].append(copy.deepcopy(payload['items'][0]))
        with self.assertRaises(ValueError):
            normalize_project(payload, base_config(), '2026-12-05T12:00:00Z')
        payload = fixture('valid')
        payload['errors'] = [{'message': 'partial'}]
        snapshot = normalize_project(payload, base_config(), '2026-12-05T12:00:00Z')
        self.assertFalse(snapshot['complete'])
        self.assertEqual(snapshot['errors'], ['partial'])


class DeliveryProjectionTests(unittest.TestCase):
    def normalize(self, name='valid', config=None):
        return normalize_project(fixture(name), config or base_config(), '2026-12-05T12:00:00Z')

    def test_no_config_or_no_snapshot_has_no_counts(self):
        unconfigured = derive_delivery(None, None, None, NOW)
        self.assertEqual(unconfigured['freshness'], 'unconfigured')
        self.assertNotIn('counts', unconfigured)
        missing = derive_delivery(None, None, base_config(), NOW)
        self.assertEqual(missing['freshness'], 'error')
        self.assertNotIn('counts', missing)

    def test_current_iteration_counts_and_attention(self):
        model = derive_delivery(self.normalize(), None, base_config(), NOW)
        self.assertEqual(model['freshness'], 'fresh')
        self.assertEqual(model.get('project', {}).get('title'), 'Delivery')
        self.assertEqual(model.get('project', {}).get('url'), 'https://github.com/users/login/projects/21')
        self.assertEqual(model['iteration']['id'], 'iter-1')
        self.assertEqual(model['iteration']['endDate'], '2026-12-15')
        self.assertEqual(model['counts'], {
            'total': 3, 'todo': 0, 'inProgress': 2, 'review': 0,
            'blocked': 0, 'done': 1, 'unmapped': 0,
        })
        kinds = {(item['kind'], item['number']) for item in model['attention']}
        self.assertIn(('dependency-blocked', 42), kinds)
        self.assertIn(('closed-not-done', 45), kinds)
        self.assertNotIn(('blocked', 42), kinds)
        future = next(item for item in model['items'] if item['number'] == 44)
        self.assertEqual(future['group'], 'future')

    def test_explicit_iteration_and_unmapped_status(self):
        config = base_config()
        config['selectedIterationId'] = 'iter-2'
        model = derive_delivery(self.normalize(config=config), None, config, NOW)
        self.assertEqual(model['iteration']['id'], 'iter-2')
        self.assertEqual(model['counts']['total'], 1)
        self.assertEqual(model['counts']['unmapped'], 1)
        future = next(item for item in model['items'] if item['number'] == 44)
        self.assertEqual(future['group'], 'sprint')

    def test_attempt_states_never_disguise_missing_or_invalid_data_as_fresh(self):
        missing = derive_delivery(None, {'state': 'fresh', 'errors': []}, base_config(), NOW)
        self.assertEqual(missing['freshness'], 'error')
        self.assertFalse(missing['complete'])
        attempt = {'state': 'config-invalid', 'errors': ['Current mapping is invalid']}
        model = derive_delivery(self.normalize(), attempt, base_config(), NOW)
        self.assertEqual(model['freshness'], 'config-invalid')
        self.assertTrue(model['complete'])
        self.assertEqual(model['errors'], ['Current mapping is invalid'])

    def test_mapping_change_recomputes_unmapped_coverage(self):
        snapshot = self.normalize()
        config = base_config()
        config['selectedIterationId'] = 'iter-2'
        config['fields']['status']['categories']['todo'].append('opt-unknown')
        model = derive_delivery(snapshot, None, config, NOW)
        self.assertEqual(model['counts']['todo'], 1)
        self.assertEqual(model['counts']['unmapped'], 0)
        self.assertEqual(model['coverage']['unmapped'], 0)

    def test_no_selected_iteration_distinguishes_future_and_carry_over(self):
        cases = (
            (datetime(2026, 11, 30, tzinfo=timezone.utc), 'future', 'future', None),
            (datetime(2026, 12, 10, tzinfo=timezone.utc), 'carryOver', 'future', 7),
            (datetime(2026, 12, 29, tzinfo=timezone.utc), 'carryOver', 'carryOver', None),
        )
        for now, first_group, second_group, first_duration in cases:
            with self.subTest(now=now):
                snapshot = self.normalize()
                if first_duration is not None:
                    snapshot['iterations'][0]['duration'] = first_duration
                model = derive_delivery(snapshot, None, base_config(), now)
                groups = {item['number']: item['group'] for item in model['items']}
                self.assertEqual(groups[42], first_group)
                self.assertEqual(groups[44], second_group)

    def test_no_iteration_uses_unscheduled_group(self):
        config = base_config()
        config['fields']['iteration'] = None
        model = derive_delivery(self.normalize('no-iteration', config=config), None, config, NOW)
        self.assertIsNone(model['iteration'])
        self.assertEqual(model['items'][0]['group'], 'unscheduled')
        self.assertEqual(model['counts']['todo'], 1)
        model = derive_delivery(self.normalize('valid', config=config), None, config, NOW)
        self.assertIsNone(model['iteration'])
        self.assertTrue(all(item['iterationId'] is None for item in model['items']))

    def test_stale_auth_and_identity_errors_are_honest(self):
        attempt = {'state': 'auth-error', 'observedAt': '2026-12-05T12:05:00Z', 'errors': ['expired credential']}
        model = derive_delivery(self.normalize(), attempt, base_config(), NOW)
        self.assertEqual(model['freshness'], 'auth-error')
        self.assertEqual(model['observedAt'], '2026-12-05T12:00:00Z')
        self.assertEqual(model['errors'], ['expired credential'])
        config = base_config()
        config['project']['id'] = 'PVT_other'
        model = derive_delivery(self.normalize(), None, config, NOW)
        self.assertEqual(model['freshness'], 'config-invalid')
        self.assertNotIn('counts', model)

    def test_invalid_configuration_does_not_present_snapshot_as_complete(self):
        invalid = base_config()
        invalid['repository'] = 'invalid'
        identity = base_config()
        identity['project']['id'] = 'PVT_other'
        for config in (invalid, identity):
            with self.subTest(config=config):
                model = derive_delivery(self.normalize(), None, config, NOW)
                self.assertEqual(model['freshness'], 'config-invalid')
                self.assertFalse(model['complete'])
                self.assertNotIn('counts', model)

    def test_mapping_change_applies_without_recollection(self):
        config = base_config()
        config['fields']['status']['categories']['done'].append('opt-i')
        model = derive_delivery(self.normalize(), None, config, NOW)
        self.assertEqual(model['counts']['done'], 3)

    def test_timezone_controls_iteration_start(self):
        config = base_config()
        config['calendar']['timezone'] = 'America/New_York'
        before = datetime(2026, 12, 1, 0, 30, tzinfo=timezone.utc)
        self.assertIsNone(derive_delivery(self.normalize(), None, config, before)['iteration'])
        after = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)
        self.assertEqual(derive_delivery(self.normalize(), None, config, after)['iteration']['id'], 'iter-1')


if __name__ == '__main__':
    unittest.main()
