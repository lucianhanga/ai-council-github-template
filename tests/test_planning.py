import hashlib
import importlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock


class PlanningModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_planning'), 'planning model is missing')
        self.model = importlib.import_module('tools.council_planning')

    def item(self, key='EPIC-001', **changes):
        value = {
            'key': key,
            'title': f'{key} title',
            'description': 'Small product work',
            'kind': 'epic',
            'priority': 'medium',
            'parent': '',
            'dependsOn': [],
        }
        value.update(changes)
        return value

    def milestone(self, key='RELEASE-001', **changes):
        value = {
            'key': key,
            'title': 'Walking skeleton',
            'description': 'First usable product slice',
            'dueOn': '2026-12-31',
            'state': 'open',
        }
        value.update(changes)
        return value

    def path(self):
        return self.root / '.ai/council/runtime/planning.json'

    def test_create_preserves_stable_items_and_computes_exact_revision(self):
        empty = self.model.load_plan(self.root)
        created = self.model.create_item(self.root, self.item(), empty['revision'])
        normalized = dict(self.item(), milestone='')
        expected = hashlib.sha256(json.dumps(
            {'items': [normalized], 'milestones': []}, separators=(',', ':'), sort_keys=True, ensure_ascii=True,
        ).encode()).hexdigest()
        self.assertEqual(created['revision'], expected)
        self.assertEqual(created['items'], [normalized])
        self.assertEqual(created['milestones'], [])
        self.assertEqual(self.model.load_plan(self.root)['items'], [normalized])
        self.assertEqual(self.path().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path().parent.stat().st_mode & 0o777, 0o700)

    def test_preview_orders_blockers_and_emits_native_relationships_without_publication(self):
        plan = self.model.load_plan(self.root)
        plan = self.model.create_item(self.root, self.item(), plan['revision'])
        plan = self.model.create_item(self.root, self.item(
            'FEATURE-001', kind='feature', parent='EPIC-001', dependsOn=[],
        ), plan['revision'])
        plan = self.model.create_item(self.root, self.item(
            'TASK-001', kind='task', dependsOn=['FEATURE-001'],
        ), plan['revision'])
        preview = self.model.preview_plan(self.root)
        creates = [operation['key'] for operation in preview['operations'] if operation['action'] == 'create-issue']
        self.assertEqual(creates, ['EPIC-001', 'FEATURE-001', 'TASK-001'])
        self.assertIn({'action': 'set-parent', 'key': 'FEATURE-001', 'parent': 'EPIC-001'}, preview['operations'])
        self.assertIn({'action': 'set-blocked-by', 'key': 'TASK-001', 'blockedBy': 'FEATURE-001'}, preview['operations'])
        self.assertEqual(preview['revision'], plan['revision'])
        self.assertEqual(preview['approvalStatus'], 'not-approved')
        self.assertEqual(preview['publication'], 'not-attempted')

    def test_invalid_items_and_unknown_fields_never_write(self):
        before = self.path().read_bytes() if self.path().exists() else None
        cases = (
            self.item(key='lowercase'),
            self.item(title=''),
            self.item(kind='project'),
            self.item(priority='whenever'),
            self.item(dependsOn=['MISSING-001']),
            self.item(parent='EPIC-001'),
            self.item(dependsOn=['EPIC-001']),
            self.item(dependsOn=['A-001', 'A-001']),
            self.item(parent=0),
            self.item(parent=None),
            self.item(parent=[]),
            self.item(kind=[]),
            self.item(priority={}),
            self.item(key=[]),
            self.item(unknown='raw'),
        )
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.model.create_item(self.root, value, self.model.load_plan(self.root)['revision'])
                current = self.path().read_bytes() if self.path().exists() else None
                self.assertEqual(current, before)

    def test_duplicate_key_and_cycles_preserve_previous_valid_plan(self):
        plan = self.model.load_plan(self.root)
        plan = self.model.create_item(self.root, self.item('A-001', kind='feature'), plan['revision'])
        plan = self.model.create_item(self.root, self.item('B-001', kind='feature', dependsOn=['A-001']), plan['revision'])
        before = self.path().read_bytes()
        with self.assertRaises(ValueError):
            self.model.create_item(self.root, self.item('A-001', kind='feature'), plan['revision'])
        with self.assertRaises(ValueError):
            self.model.update_item(self.root, 'A-001', self.item('A-001', kind='feature', dependsOn=['B-001']), plan['revision'])
        with self.assertRaises(ValueError):
            self.model.update_item(self.root, 'A-001', self.item('A-001', kind='feature', parent='B-001'), plan['revision'])
        self.assertEqual(self.path().read_bytes(), before)

    def test_edit_delete_and_stale_base_revision_preserve_unrelated_items(self):
        plan = self.model.load_plan(self.root)
        plan = self.model.create_item(self.root, self.item('A-001', kind='feature'), plan['revision'])
        plan = self.model.create_item(self.root, self.item('B-001', kind='feature'), plan['revision'])
        edited = self.model.update_item(self.root, 'A-001', self.item('A-001', kind='feature', title='Edited'), plan['revision'])
        self.assertEqual(edited['items'][0]['title'], 'Edited')
        self.assertEqual(edited['items'][1]['key'], 'B-001')
        with self.assertRaises(self.model.RevisionConflict):
            self.model.update_item(self.root, 'B-001', self.item('B-001', kind='feature', title='Conflict'), plan['revision'])
        remaining = self.model.delete_item(self.root, 'B-001', edited['revision'])
        self.assertEqual([item['key'] for item in remaining['items']], ['A-001'])
        self.assertNotEqual(remaining['revision'], edited['revision'])

    def test_approval_is_exact_current_human_and_becomes_stale_after_edit(self):
        plan = self.model.create_item(self.root, self.item(), self.model.load_plan(self.root)['revision'])
        for alias in ('kimi_cli', 'Claude Code', 'codex'):
            with self.subTest(alias=alias):
                with self.assertRaises(ValueError):
                    self.model.approve_plan(self.root, plan['revision'], alias)
        approved = self.model.approve_plan(self.root, plan['revision'], 'human-owner')
        self.assertEqual(approved['approvalStatus'], 'approved')
        self.assertEqual(approved['approval']['approver'], 'human-owner')
        self.assertEqual(approved['approval']['revision'], plan['revision'])
        self.assertTrue(approved['approval']['decidedAt'].endswith('Z'))
        with self.assertRaises(self.model.RevisionConflict):
            self.model.approve_plan(self.root, '0' * 64, 'human-owner')
        edited = self.model.update_item(
            self.root, 'EPIC-001', self.item(title='Changed after approval'), plan['revision'],
        )
        self.assertEqual(edited['approvalStatus'], 'stale')
        self.assertEqual(edited['approval']['revision'], plan['revision'])
        self.assertNotEqual(edited['revision'], plan['revision'])

    def test_concurrent_base_revision_writes_are_locked_and_one_conflicts(self):
        self.assertTrue(hasattr(self.model, 'planning_lock'), 'planning mutations need an interprocess lock')
        plan = self.model.create_item(self.root, self.item('A-001', kind='feature'), self.model.load_plan(self.root)['revision'])
        plan = self.model.create_item(self.root, self.item('B-001', kind='feature'), plan['revision'])
        before = self.path().read_bytes()
        code = 'import json, pathlib, sys\nfrom tools.council_planning import RevisionConflict, update_item\ntry:\n    update_item(pathlib.Path(sys.argv[1]), sys.argv[2], json.loads(sys.argv[3]), sys.argv[4])\nexcept RevisionConflict as error:\n    print(error)\n    sys.exit(1)'
        processes = []
        with self.model.planning_lock(self.root):
            for key in ('A-001', 'B-001'):
                value = self.item(key, kind='feature', title=f'{key} concurrent edit')
                processes.append(subprocess.Popen([
                    sys.executable, '-c', code, str(self.root), key, json.dumps(value), plan['revision'],
                ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            time.sleep(0.2)
            self.assertTrue(all(process.poll() is None for process in processes))
            self.assertEqual(self.path().read_bytes(), before)
        outcomes = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=10)
            outcomes.append(process.returncode)
            self.assertNotIn('Traceback', stderr)
        self.assertEqual(sorted(outcomes), [0, 1])
        final = self.model.load_plan(self.root)
        self.assertEqual(sum(item['title'].endswith('concurrent edit') for item in final['items']), 1)

    def test_atomic_failure_and_symlink_paths_preserve_existing_plan(self):
        plan = self.model.create_item(self.root, self.item(), self.model.load_plan(self.root)['revision'])
        before = self.path().read_bytes()
        real_write = self.model.atomic_write

        def fail_plan(path, body):
            if pathlib.Path(path).name == 'planning.json':
                raise OSError('injected replacement failure')
            real_write(path, body)

        with unittest.mock.patch('tools.council_planning.atomic_write', side_effect=fail_plan):
            with self.assertRaises(OSError):
                self.model.update_item(self.root, 'EPIC-001', self.item(title='Must not persist'), plan['revision'])
        self.assertEqual(self.path().read_bytes(), before)
        self.path().unlink()
        self.path().symlink_to(self.root.parent / 'outside-plan.json')
        with self.assertRaises(ValueError):
            self.model.load_plan(self.root)

    def test_malformed_unknown_or_wrong_revision_records_fail_closed(self):
        plan = self.model.create_item(self.root, self.item(), self.model.load_plan(self.root)['revision'])
        original = self.path().read_bytes()
        for mutate in (
            lambda value: value.update(rawTranscript='not allowed'),
            lambda value: value.update(revision='0' * 64),
            lambda value: value.update(approval={'approver': 'human', 'decision': 'approved', 'revision': [], 'decidedAt': '2026-12-05T00:00:00Z'}),
            lambda value: value['items'][0].update(key='missing-schema'),
        ):
            value = json.loads(original)
            mutate(value)
            self.path().write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                self.model.load_plan(self.root)
        self.path().write_bytes(original)
        self.assertEqual(self.model.load_plan(self.root)['revision'], plan['revision'])

    def test_milestone_crud_assignment_and_preview_order(self):
        plan = self.model.load_plan(self.root)
        plan = self.model.create_milestone(self.root, self.milestone(), plan['revision'])
        self.assertEqual(plan['milestones'], [self.milestone()])
        plan = self.model.create_item(self.root, self.item(milestone='RELEASE-001'), plan['revision'])
        self.assertEqual(plan['items'][0]['milestone'], 'RELEASE-001')
        edited = self.model.update_milestone(
            self.root, 'RELEASE-001', self.milestone(title='MVP', dueOn=''), plan['revision'],
        )
        self.assertEqual(edited['milestones'][0]['title'], 'MVP')
        self.assertEqual(edited['items'], plan['items'])
        preview = self.model.preview_plan(self.root)
        self.assertEqual(preview['operations'][0]['action'], 'create-milestone')
        self.assertEqual(preview['operations'][0]['key'], 'RELEASE-001')
        self.assertEqual(preview['operations'][1]['milestone'], 'RELEASE-001')
        remaining = self.model.delete_item(self.root, 'EPIC-001', edited['revision'])
        remaining = self.model.delete_milestone(self.root, 'RELEASE-001', remaining['revision'])
        self.assertEqual(remaining['milestones'], [])

    def test_invalid_milestones_and_references_never_write(self):
        plan = self.model.create_milestone(
            self.root, self.milestone(), self.model.load_plan(self.root)['revision'],
        )
        before = self.path().read_bytes()
        cases = (
            self.milestone(key='lowercase'),
            self.milestone(title=''),
            self.milestone(description='x' * 4001),
            self.milestone(dueOn='2026-02-30'),
            self.milestone(dueOn='31-12-2026'),
            self.milestone(dueOn=None),
            self.milestone(state='closed'),
            self.milestone(unknown='raw'),
        )
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.model.create_milestone(self.root, value, plan['revision'])
                self.assertEqual(self.path().read_bytes(), before)
        with self.assertRaises(ValueError):
            self.model.create_milestone(self.root, self.milestone(), plan['revision'])
        with self.assertRaises(ValueError):
            self.model.create_item(self.root, self.item(milestone='MISSING-001'), plan['revision'])
        self.assertEqual(self.path().read_bytes(), before)

    def test_assigned_milestone_deletion_and_stale_writes_preserve_plan(self):
        plan = self.model.create_milestone(
            self.root, self.milestone(), self.model.load_plan(self.root)['revision'],
        )
        plan = self.model.create_item(self.root, self.item(milestone='RELEASE-001'), plan['revision'])
        before = self.path().read_bytes()
        with self.assertRaises(ValueError):
            self.model.delete_milestone(self.root, 'RELEASE-001', plan['revision'])
        with self.assertRaises(self.model.RevisionConflict):
            self.model.update_milestone(
                self.root, 'RELEASE-001', self.milestone(title='Conflict'), '0' * 64,
            )
        self.assertEqual(self.path().read_bytes(), before)

    def test_milestone_and_assignment_edits_make_approval_stale(self):
        plan = self.model.create_milestone(
            self.root, self.milestone(), self.model.load_plan(self.root)['revision'],
        )
        plan = self.model.create_item(self.root, self.item(), plan['revision'])
        approved = self.model.approve_plan(self.root, plan['revision'], 'human-owner')
        changed = self.model.update_milestone(
            self.root, 'RELEASE-001', self.milestone(title='Changed'), approved['revision'],
        )
        self.assertEqual(changed['approvalStatus'], 'stale')
        approved = self.model.approve_plan(self.root, changed['revision'], 'human-owner')
        assigned = self.model.update_item(
            self.root, 'EPIC-001', self.item(milestone='RELEASE-001'), approved['revision'],
        )
        self.assertEqual(assigned['approvalStatus'], 'stale')
        self.assertNotEqual(assigned['revision'], approved['revision'])

    def test_pre_milestone_plan_normalizes_without_writing_and_stales_approval(self):
        items = [self.item()]
        old_revision = hashlib.sha256(json.dumps(
            items, separators=(',', ':'), sort_keys=True, ensure_ascii=True,
        ).encode()).hexdigest()
        old = {
            'schema': 1, 'items': items, 'revision': old_revision,
            'createdAt': '2026-12-05T00:00:00Z', 'updatedAt': '2026-12-05T00:00:00Z',
            'approval': {
                'approver': 'human-owner', 'decision': 'approved',
                'revision': old_revision, 'decidedAt': '2026-12-05T00:00:00Z',
            },
        }
        self.path().parent.mkdir(parents=True)
        self.path().write_text(json.dumps(old))
        before = self.path().read_bytes()
        loaded = self.model.load_plan(self.root)
        self.assertEqual(loaded['milestones'], [])
        self.assertEqual(loaded['items'][0]['milestone'], '')
        self.assertEqual(loaded['approvalStatus'], 'stale')
        self.assertNotEqual(loaded['revision'], old_revision)
        self.assertEqual(self.path().read_bytes(), before)
        old['revision'] = '0' * 64
        old['approval']['revision'] = '0' * 64
        self.path().write_text(json.dumps(old))
        with self.assertRaises(ValueError):
            self.model.load_plan(self.root)


if __name__ == '__main__':
    unittest.main()
